-- CR-001 · Aggiungere i compiti in linguaggio naturale (acquisizione conversazionale).
-- Una «acquisizione» raccoglie i messaggi dello studente, la proposta corrente (righe tipizzate) e l'esito della
-- conferma unica. Nessuna scrittura in agenda prima della conferma: le righe vivono solo qui.
CREATE TABLE ingest.capture (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES app.household(id),
  profile_id   uuid,
  state        text NOT NULL DEFAULT 'REVIEW' CHECK (state IN ('REVIEW', 'APPLIED', 'CANCELLED', 'NOTE')),
  revision     int  NOT NULL DEFAULT 1 CHECK (revision >= 1),
  reference_at timestamptz NOT NULL DEFAULT now(),   -- istante di invio del primo messaggio (date relative)
  items        jsonb NOT NULL DEFAULT '[]',          -- righe della proposta
  question     jsonb,                                -- una sola domanda per volta
  notices      jsonb NOT NULL DEFAULT '[]',          -- avvisi brevi (riga corretta, nulla da aggiungere…)
  outcome      jsonb,                                -- esito persistente dopo la conferma
  next_item    int  NOT NULL DEFAULT 1,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  applied_at   timestamptz,
  UNIQUE (id, household_id)
);
CREATE INDEX capture_recent ON ingest.capture(household_id, updated_at DESC);

-- Messaggi: testo dello studente. Mai nei log; si cancella con l'acquisizione.
CREATE TABLE ingest.capture_message (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL,
  capture_id   uuid NOT NULL,
  seq          int  NOT NULL CHECK (seq >= 1),
  text         text NOT NULL CHECK (length(text) BETWEEN 1 AND 4000),
  sent_at      timestamptz NOT NULL,
  status       text NOT NULL DEFAULT 'PENDING'
               CHECK (status IN ('PENDING', 'DONE', 'UNHANDLED', 'FAILED', 'SUPERSEDED')),
  error_code   text,
  base_revision int NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (capture_id, seq),
  FOREIGN KEY (capture_id, household_id) REFERENCES ingest.capture(id, household_id) ON DELETE CASCADE
);

-- Bozze nate da un'acquisizione: righe rinviate in «Da chiarire» e impegni confermati.
ALTER TABLE ingest.draft DROP CONSTRAINT draft_origin_check;
ALTER TABLE ingest.draft ADD CONSTRAINT draft_origin_check CHECK (origin IN ('AI', 'MANUAL', 'CAPTURE'));
ALTER TABLE ingest.draft ADD COLUMN capture_id uuid;
ALTER TABLE ingest.draft ADD COLUMN capture_item text;
ALTER TABLE ingest.draft ADD CONSTRAINT draft_capture_fk
  FOREIGN KEY (capture_id, household_id) REFERENCES ingest.capture(id, household_id) ON DELETE SET NULL (capture_id);
CREATE UNIQUE INDEX draft_capture_item ON ingest.draft(capture_id, capture_item) WHERE capture_id IS NOT NULL;

GRANT SELECT, INSERT, UPDATE, DELETE ON ingest.capture, ingest.capture_message TO passo_core;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ingest.capture', 'ingest.capture_message']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;

ALTER TABLE lab.ai_usage DROP CONSTRAINT ai_usage_operation_check;
ALTER TABLE lab.ai_usage ADD CONSTRAINT ai_usage_operation_check
  CHECK (operation IN ('HINT', 'FORMULARY', 'CAPTURE'));
