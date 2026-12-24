-- CR-004 O7 · Mappa di ripasso. La preferenza «Posso usare una mappa mentre ripeto» del profilo e gli strumenti
-- usati in una prova. Nessuna diagnosi e nessun motivo: solo la scelta. La mappa non ha dati suoi.
CREATE TABLE app.oral_pref (
  profile_id   uuid PRIMARY KEY,
  household_id uuid NOT NULL,
  map_allowed  boolean NOT NULL DEFAULT false,
  updated_at   timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);

GRANT SELECT, INSERT, UPDATE, DELETE ON app.oral_pref TO passo_core;
ALTER TABLE app.oral_pref ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.oral_pref FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.oral_pref TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

ALTER TABLE app.oral_session
  ADD COLUMN tools text[] NOT NULL DEFAULT '{}' CHECK (tools <@ ARRAY['MAPPA']::text[]);

-- «Elimina tutti i miei dati» (0023) comprende anche la preferenza. Il resto è invariato.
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
    'app.oral_pref', 'app.oral_hint', 'app.oral_outcome', 'app.oral_evidence', 'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
