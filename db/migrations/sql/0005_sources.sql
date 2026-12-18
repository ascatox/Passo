-- Passo · Fase 5 · fonti (B15, B16, B19).
-- Eseguito da db/migrations/versions/0005_sources.py con il ruolo di migrazione.
-- Stesse regole degli schemi precedenti: RLS forzata per famiglia, nessun privilegio a PUBLIC,
-- i ruoli runtime non possiedono tabelle e non hanno BYPASSRLS.

-- ------------------------------------------------------ catalogo chiuso ------

-- Il catalogo sintetico contiene ora due scopi: EXTRACTION (casi di importazione, come prima) e MATERIAL
-- (materiali di studio caricabili come fonti). Solo i file del catalogo si possono caricare (RN03, §3.5).
ALTER TABLE lab.synthetic_catalog
  DROP CONSTRAINT synthetic_catalog_id_check,
  DROP CONSTRAINT synthetic_catalog_mime_check,
  DROP CONSTRAINT synthetic_catalog_file_name_check,
  ALTER COLUMN transcript DROP NOT NULL,
  ALTER COLUMN expected DROP NOT NULL,
  ADD COLUMN purpose      text NOT NULL DEFAULT 'EXTRACTION' CHECK (purpose IN ('EXTRACTION', 'MATERIAL')),
  ADD COLUMN printed_from int CHECK (printed_from BETWEEN 1 AND 5000),
  ADD COLUMN subject      text,
  ADD COLUMN size_bytes   int CHECK (size_bytes BETWEEN 1 AND 10485760),
  ADD CONSTRAINT synthetic_catalog_id_check CHECK (id ~ '^(case|mat)_[a-z0-9]{4,16}$'),
  ADD CONSTRAINT synthetic_catalog_mime_check CHECK (mime IN ('image/png', 'image/jpeg', 'application/pdf')),
  ADD CONSTRAINT synthetic_catalog_file_name_check CHECK (file_name ~ '^[A-Za-z0-9_-]{1,40}\.(png|jpg|pdf)$'),
  ADD CONSTRAINT synthetic_catalog_purpose_fields CHECK (
    purpose = 'MATERIAL' OR (transcript IS NOT NULL AND expected IS NOT NULL AND mime = 'image/png'));

-- --------------------------------------------------------------- fonti ------

-- Una fonte nasce dal catalogo (import, origine CATALOG) o da un caricamento verificato (origine UPLOAD).
-- PENDING_UPLOAD: prenotata, oggetto non ancora verificato. READY: verificata. REJECTED: controllo fallito,
-- oggetto eliminato. DELETED: tombstone (id, famiglia, sha256, date), senza contenuti né etichetta.
ALTER TABLE ingest.source
  DROP CONSTRAINT source_household_id_sha256_key,
  ADD COLUMN origin       text NOT NULL DEFAULT 'CATALOG' CHECK (origin IN ('CATALOG', 'UPLOAD')),
  ADD COLUMN status       text NOT NULL DEFAULT 'READY'
                          CHECK (status IN ('PENDING_UPLOAD', 'READY', 'REJECTED', 'DELETED')),
  ADD COLUMN label        text,
  ADD COLUMN mime         text CHECK (mime IN ('image/png', 'image/jpeg', 'application/pdf')),
  ADD COLUMN size_bytes   int,
  ADD COLUMN page_count   int,
  ADD COLUMN reject_code  text,
  ADD COLUMN upload_expires_at timestamptz,
  ADD COLUMN ready_at     timestamptz,
  ADD COLUMN deleted_at   timestamptz,
  -- Oggetto nel BlobStore: PRESENT finché esiste, GONE dopo l'eliminazione confermata (anche dallo sweeper).
  ADD COLUMN blob_state   text NOT NULL DEFAULT 'NONE' CHECK (blob_state IN ('NONE', 'PRESENT', 'GONE')),
  ADD CONSTRAINT source_deleted_is_empty CHECK (status <> 'DELETED' OR (deleted_at IS NOT NULL AND label IS NULL));
-- Stesso file nella stessa famiglia = stessa fonte, ma dopo una cancellazione o un rifiuto si può ricaricare.
CREATE UNIQUE INDEX source_one_live_per_hash ON ingest.source(household_id, sha256)
  WHERE status IN ('PENDING_UPLOAD', 'READY');

-- Pagine (RF09): posizione nel file (page_index, da 0) distinta dal numero stampato, se noto.
CREATE TABLE ingest.source_page (
  source_id      uuid NOT NULL,
  household_id   uuid NOT NULL,
  page_index     int  NOT NULL CHECK (page_index BETWEEN 0 AND 19),
  printed_number int  CHECK (printed_number BETWEEN 1 AND 5000),
  text           text,
  text_origin    text NOT NULL CHECK (text_origin IN ('DOCUMENT_TEXT', 'OCR', 'NONE')),
  PRIMARY KEY (source_id, page_index),
  CHECK ((text_origin = 'NONE') = (text IS NULL)),
  FOREIGN KEY (source_id, household_id) REFERENCES ingest.source(id, household_id) ON DELETE CASCADE
);

-- ------------------------------------------------------------- ricerca ------

CREATE SCHEMA search;
REVOKE ALL ON SCHEMA search FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA search REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA search REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Ricerca testuale prima degli embedding (§4.4): un estratto per paragrafo, indice GIN sul tsvector italiano.
CREATE TABLE search.chunk (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL,
  source_id    uuid NOT NULL,
  page_index   int  NOT NULL,
  ord          int  NOT NULL CHECK (ord >= 0),
  text         text NOT NULL CHECK (length(text) BETWEEN 1 AND 2000),
  tsv          tsvector GENERATED ALWAYS AS (to_tsvector('italian', text)) STORED,
  UNIQUE (source_id, page_index, ord),
  FOREIGN KEY (source_id, page_index) REFERENCES ingest.source_page(source_id, page_index) ON DELETE CASCADE
);
CREATE INDEX chunk_tsv ON search.chunk USING gin (tsv);
CREATE INDEX chunk_household ON search.chunk (household_id, source_id);

-- ------------------------------------------------- studio con le fonti -----

-- RF14: si cerca solo tra i materiali scelti per quella sessione.
CREATE TABLE app.session_source (
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  source_id    uuid NOT NULL,
  added_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, source_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (source_id, household_id) REFERENCES ingest.source(id, household_id)
);
CREATE INDEX session_source_by_source ON app.session_source(source_id);

-- Indizio con fonte (B16, RF15). request_id generato dal client: ripetere la richiesta non chiama di nuovo il
-- modello e non duplica nulla (T07). response contiene testo e citazioni: si elimina con la fonte (B19).
CREATE TABLE app.help_event (
  request_id   uuid PRIMARY KEY,
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  step_id      text NOT NULL,
  origin       text NOT NULL CHECK (origin IN ('CURATED', 'AI')),
  outcome      text NOT NULL CHECK (outcome IN ('OK', 'NO_SOURCE', 'UNAVAILABLE', 'INVALID', 'SOURCE_DELETED')),
  source_ids   uuid[] NOT NULL DEFAULT '{}',
  response     jsonb NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);
CREATE INDEX help_event_sources ON app.help_event USING gin (source_ids);

-- Consumi AI senza contenuti (RN07): una riga per chiamata, anche in replay (costo noto zero).
CREATE TABLE lab.ai_usage (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  household_id uuid NOT NULL,
  operation    text NOT NULL CHECK (operation IN ('HINT')),
  mode         text NOT NULL CHECK (mode IN ('REPLAY', 'LIVE')),
  outcome      text NOT NULL,
  cost_known   boolean NOT NULL,
  cost_eur     numeric(10, 4),
  latency_ms   int,
  at           timestamptz NOT NULL DEFAULT now()
);

-- Note salvate da un indizio con fonte: le fonti citate, per eliminarle con la fonte (B19). La revisione della
-- sessione cresce quando il server toglie dati derivati, così il client scarta la sua copia in cache.
ALTER TABLE app.note ADD COLUMN source_ids uuid[] NOT NULL DEFAULT '{}';
CREATE INDEX note_sources ON app.note USING gin (source_ids);
ALTER TABLE app.study_session ADD COLUMN revision int NOT NULL DEFAULT 0 CHECK (revision >= 0);

-- Impegni confermati la cui fonte è stata eliminata: restano, con la nota «fonte eliminata» (§3.10).
ALTER TABLE app.commitment ADD COLUMN source_deleted_at timestamptz;

-- ---------------------------------------------------------- permessi --------

GRANT USAGE ON SCHEMA search TO passo_core;
GRANT DELETE ON ingest.source_page TO passo_core;
GRANT SELECT, INSERT ON ingest.source_page TO passo_core;
GRANT SELECT, INSERT, DELETE ON search.chunk TO passo_core;
GRANT SELECT, INSERT, DELETE ON app.session_source TO passo_core;
GRANT SELECT, INSERT, DELETE ON app.help_event TO passo_core;
GRANT INSERT ON lab.ai_usage TO passo_core;
-- B19: la cancellazione rimuove bozze non confermate, risposte memorizzate e derivati della fonte.
GRANT DELETE ON ingest.draft, ingest.draft_change, ingest.idempotency TO passo_core;
GRANT DELETE ON app.session_event, app.summary TO passo_core;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ingest.source_page', 'search.chunk', 'app.session_source', 'app.help_event',
                           'lab.ai_usage']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;

-- ------------------------------------------------------------- sweeper ------

-- Lo sweeper (chiamato dal worker attraverso l'API interna del core) deve vedere tutte le famiglie, ma solo
-- questi identificativi: prenotazioni scadute e oggetti ancora presenti di fonti eliminate o rifiutate.
CREATE FUNCTION ingest.sweep_candidates(p_pending_age_s int)
RETURNS TABLE (household_id uuid, source_id uuid, reason text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT s.household_id, s.id, 'PENDING_EXPIRED'
    FROM ingest.source s
   WHERE s.status = 'PENDING_UPLOAD' AND s.created_at < now() - make_interval(secs => p_pending_age_s)
  UNION ALL
  SELECT s.household_id, s.id, 'BLOB_LEFT'
    FROM ingest.source s
   WHERE s.status IN ('DELETED', 'REJECTED') AND s.blob_state = 'PRESENT'
  UNION ALL
  SELECT j.household_id, j.source_id, 'JOB_ON_DELETED_SOURCE'
    FROM ingest.import_job j JOIN ingest.source s ON s.id = j.source_id
   WHERE s.status = 'DELETED' AND j.status IN ('QUEUED', 'RUNNING')
$$;

-- Oggetti nel BlobStore senza una fonte viva: lo sweeper li elimina (§3.5).
CREATE FUNCTION ingest.blob_is_live(p_household uuid, p_source uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT 1 FROM ingest.source s WHERE s.id = p_source AND s.household_id = p_household
                    AND s.status IN ('PENDING_UPLOAD', 'READY'))
$$;

REVOKE ALL ON FUNCTION ingest.sweep_candidates(int), ingest.blob_is_live(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ingest.sweep_candidates(int), ingest.blob_is_live(uuid, uuid) TO passo_core;
