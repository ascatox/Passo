-- CR-004 O4 · Contestazione di un'osservazione e risultati conservati alla chiusura. Gli esiti conservati non
-- contengono frasi dello studente né della fonte: titolo, esito prima e dopo, pagina e versione della fonte.
ALTER TABLE app.oral_evidence
  ADD COLUMN contested    boolean NOT NULL DEFAULT false,
  ADD COLUMN contest_note text CHECK (length(contest_note) <= 500);

CREATE TABLE app.oral_outcome (
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  concept_id   text NOT NULL,
  ord          int  NOT NULL,
  title        text NOT NULL,
  first_status text NOT NULL CHECK (first_status IN ('EXPOSED', 'PARTIAL', 'CONTRAST', 'NOT_MENTIONED', 'TO_VERIFY')),
  after_status text CHECK (after_status IN ('EXPOSED', 'PARTIAL', 'CONTRAST', 'NOT_MENTIONED', 'TO_VERIFY')),
  contested    boolean NOT NULL DEFAULT false,
  refs         jsonb NOT NULL DEFAULT '[]',  -- [{source_id, source_sha, page_index, printed_number}]
  rule_version text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, concept_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE
);

GRANT SELECT, INSERT, UPDATE, DELETE ON app.oral_outcome TO passo_core;
ALTER TABLE app.oral_outcome ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.oral_outcome FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.oral_outcome TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

-- «Elimina tutti i miei dati» (0021) comprende anche gli esiti conservati. Il resto è invariato.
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
    'app.oral_outcome', 'app.oral_evidence', 'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
