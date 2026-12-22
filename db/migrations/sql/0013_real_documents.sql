-- Fase 7b (decisione D6): documenti veri con consenso dell'adulto e cancellazione automatica.

-- Registro del consenso: solo aggiunte. Lo stato della famiglia è l'ultimo evento. Nessun contenuto, nessun nome:
-- chi (sub di Supabase Auth), quale versione della nota informativa, per quanti giorni, quando.
CREATE TABLE app.document_consent (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  household_id   uuid NOT NULL REFERENCES app.household(id),
  action         text NOT NULL CHECK (action IN ('GRANTED', 'REVOKED')),
  notice_version text NOT NULL CHECK (notice_version ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]{1,3}$'),
  retention_days int  NOT NULL CHECK (retention_days BETWEEN 1 AND 30),
  user_id        uuid NOT NULL,
  at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX document_consent_last ON app.document_consent(household_id, id DESC);
GRANT SELECT, INSERT ON app.document_consent TO passo_core;
ALTER TABLE app.document_consent ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.document_consent FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.document_consent TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

-- Fonti vere: nessuna voce del catalogo sintetico, scadenza obbligatoria una volta verificate.
ALTER TABLE ingest.source
  ALTER COLUMN catalog_id DROP NOT NULL,
  ADD COLUMN expires_at timestamptz,
  ADD CONSTRAINT source_real_is_upload CHECK (catalog_id IS NOT NULL OR origin = 'UPLOAD'),
  ADD CONSTRAINT source_real_expires CHECK (catalog_id IS NOT NULL OR status <> 'READY' OR expires_at IS NOT NULL);
CREATE INDEX source_expiring ON ingest.source(expires_at) WHERE status = 'READY' AND expires_at IS NOT NULL;

-- Lo sweeper trova anche le fonti scadute (conservazione limitata).
CREATE OR REPLACE FUNCTION ingest.sweep_candidates(p_pending_age_s int)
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
  UNION ALL
  SELECT s.household_id, s.id, 'RETENTION_EXPIRED'
    FROM ingest.source s
   WHERE s.status = 'READY' AND s.expires_at IS NOT NULL AND s.expires_at <= now()
$$;

-- «Elimina tutti i miei dati»: tutto ciò che la famiglia ha prodotto, in una transazione. Restano l'account, i
-- profili con preferenze e disponibilità (configurazione) e il registro del consenso (senza contenuti).
-- SECURITY DEFINER perché passo_core non ha DELETE su tutte le tabelle; agisce solo sulla famiglia della
-- transazione (app.current_household), mai su un'altra.
CREATE FUNCTION app.erase_household_data()
RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  hid uuid := app.current_household();
  total int := 0;
  n int;
  t text;
BEGIN
  IF hid IS NULL THEN
    RAISE EXCEPTION 'nessuna famiglia nella transazione';
  END IF;
  PERFORM pgmq.archive('import_jobs', q.msg_id)
     FROM pgmq.q_import_jobs q
    WHERE q.message->>'job_id' IN (SELECT id::text FROM ingest.import_job WHERE household_id = hid);
  UPDATE ingest.import_job SET previous_job_id = NULL WHERE household_id = hid;
  FOREACH t IN ARRAY ARRAY[
    'app.formulary_entry', 'app.formulary', 'app.help_event', 'app.session_source', 'lab.ai_usage',
    'search.chunk', 'ingest.source_page', 'app.summary', 'app.note', 'app.session_event', 'app.study_session',
    'app.plan_block', 'app.plan', 'ingest.conflict', 'app.commitment_distinct', 'app.work_item', 'app.commitment',
    'ingest.draft_change', 'ingest.draft', 'ingest.capture_message', 'ingest.capture', 'ingest.job_attempt',
    'ingest.import_job', 'ingest.idempotency', 'ingest.source', 'lab.import_trial']
  LOOP
    EXECUTE format('DELETE FROM %s WHERE household_id = $1', t) USING hid;
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
  END LOOP;
  RETURN total;
END $$;
REVOKE ALL ON FUNCTION app.erase_household_data() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.erase_household_data() TO passo_core;
