-- CR-003 I9 · regole di adattamento. Le proposte non si salvano: si ricalcolano dai tentativi. Restano solo due scelte
-- dello studente: la prova iniziale di un'abilità (iniziata, saltata o chiusa) e la conferma di un errore ipotizzato.
ALTER TABLE app.attempt ADD COLUMN error_confirmed boolean;

CREATE TABLE app.skill_check (
  profile_id   uuid NOT NULL,
  household_id uuid NOT NULL,
  skill_id     text NOT NULL CHECK (skill_id ~ '^[a-z0-9-]{2,40}$'),
  started_at   timestamptz NOT NULL DEFAULT now(),
  ended_at     timestamptz,
  PRIMARY KEY (profile_id, skill_id),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);
GRANT SELECT, INSERT, UPDATE, DELETE ON app.skill_check TO passo_core;
ALTER TABLE app.skill_check ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.skill_check FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.skill_check TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

-- «Elimina tutti i miei dati» (0015) comprende anche le prove iniziali. Il resto della funzione è invariato.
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
    'app.learning_goal', 'app.skill_check', 'app.formulary_entry', 'app.formulary', 'app.help_event', 'app.session_source',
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
