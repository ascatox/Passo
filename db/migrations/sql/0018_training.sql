-- CR-003 I10 · allenamento 3-8-4. È una sessione di studio con tre fasi salvate all'avvio; il piano del giorno non si
-- tocca. training_decision tiene una scelta al giorno («Inizia» o «Più tardi») con la copia del motivo mostrato.
ALTER TABLE app.study_session
  ADD COLUMN training jsonb,
  ADD COLUMN guide_exercise_id text,
  ADD CONSTRAINT study_session_training CHECK ((training IS NULL) = (guide_exercise_id IS NULL)
    AND (training IS NULL OR (book IS NULL AND plan_id IS NULL)));
ALTER TABLE app.attempt ADD COLUMN step_id text CHECK (length(step_id) BETWEEN 1 AND 40);

CREATE TABLE app.training_decision (
  profile_id   uuid NOT NULL,
  household_id uuid NOT NULL,
  day          date NOT NULL,
  skill_id     text NOT NULL CHECK (skill_id ~ '^[a-z0-9-]{2,40}$'),
  status       text NOT NULL CHECK (status IN ('ACCEPTED', 'POSTPONED')),
  offer        jsonb NOT NULL,
  session_id   uuid,
  decided_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (profile_id, day),
  CHECK ((status = 'ACCEPTED') = (session_id IS NOT NULL)),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);
GRANT SELECT, INSERT, UPDATE, DELETE ON app.training_decision TO passo_core;
ALTER TABLE app.training_decision ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.training_decision FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.training_decision TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

-- «Elimina tutti i miei dati» (0017) comprende anche le scelte sugli allenamenti. Il resto è invariato.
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
