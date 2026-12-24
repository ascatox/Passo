-- CR-004 O2 · Materiale scelto e griglia dei concetti attesi. Le citazioni della fonte stanno solo qui
-- (oral_concept.refs e body) e spariscono con la fonte, con lo scarto, con la scadenza e con il testo della prova.
ALTER TABLE app.oral_session
  ADD COLUMN materials_revision      int  NOT NULL DEFAULT 0,
  ADD COLUMN pasted_text             text CHECK (length(pasted_text) <= 8000),
  ADD COLUMN grid_revision           int  NOT NULL DEFAULT 0,
  ADD COLUMN grid_state              text NOT NULL DEFAULT 'NONE'
    CHECK (grid_state IN ('NONE', 'DRAFT', 'CONFIRMED', 'STALE')),
  ADD COLUMN grid_confirmed_revision int,
  ADD COLUMN grid_request_id         uuid;

-- Pagine scelte: la versione della fonte (sha256) è quella del momento della scelta.
CREATE TABLE app.oral_source (
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  ord          int  NOT NULL,
  source_id    uuid NOT NULL,
  source_sha   text NOT NULL,
  page_index   int[] NOT NULL,
  PRIMARY KEY (session_id, source_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE
);
CREATE INDEX oral_source_source ON app.oral_source (source_id);

CREATE TABLE app.oral_concept (
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  concept_id   text NOT NULL CHECK (length(concept_id) BETWEEN 2 AND 60),
  ord          int  NOT NULL,
  body         jsonb NOT NULL,
  refs         jsonb NOT NULL,
  excluded     boolean NOT NULL DEFAULT false,
  edited       boolean NOT NULL DEFAULT false,
  origin       text NOT NULL CHECK (origin IN ('CURATED', 'RULES', 'STUDENT', 'MODEL')),
  PRIMARY KEY (session_id, concept_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.oral_source', 'app.oral_concept']
  LOOP
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %s TO passo_core', t);
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;

-- «Elimina tutti i miei dati» (0019) comprende anche materiale scelto e griglie. Il resto è invariato.
CREATE OR REPLACE FUNCTION app.erase_household_data()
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
    'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
    'app.training_decision', 'app.learning_goal', 'app.skill_check', 'app.formulary_entry', 'app.formulary', 'app.help_event', 'app.session_source',
    'lab.ai_usage', 'search.chunk', 'ingest.source_page', 'app.summary', 'app.note', 'app.session_event', 'app.study_session',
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
