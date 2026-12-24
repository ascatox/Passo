-- CR-004 O3 · Prove del confronto. Ogni riga lega un punto alle revisioni dei turni e della griglia che l'hanno
-- prodotta: se una di queste cambia la riga si cancella. Le citazioni (dello studente e della fonte) stanno solo qui.
ALTER TABLE app.oral_turn
  ADD COLUMN concept_id text CHECK (length(concept_id) BETWEEN 2 AND 60),  -- turno su un solo punto
  ADD COLUMN question   jsonb;                                             -- la domanda a cui risponde
ALTER TABLE app.oral_session
  ADD COLUMN compare_request_id uuid,
  ADD COLUMN source_choices     jsonb NOT NULL DEFAULT '[]',  -- punti scelti quando due fonti non coincidono
  ADD COLUMN source_conflicts   jsonb NOT NULL DEFAULT '[]';  -- [{kind, concepts: [a, b]}], solo ID

CREATE TABLE app.oral_evidence (
  id              uuid PRIMARY KEY,
  household_id    uuid NOT NULL,
  session_id      uuid NOT NULL,
  concept_id      text NOT NULL,
  follow_up       boolean NOT NULL DEFAULT false,  -- risposta a un punto ripetuto dopo
  turn_id         uuid,                            -- il turno citato, se c'è
  turns           jsonb NOT NULL,                  -- [{turnId, revision}] confrontati
  grid_revision   int  NOT NULL,
  status          text NOT NULL CHECK (status IN ('EXPOSED', 'PARTIAL', 'CONTRAST', 'NOT_MENTIONED', 'TO_VERIFY')),
  reason          text NOT NULL,
  student_quotes  jsonb NOT NULL DEFAULT '[]',
  source_quotes   jsonb NOT NULL DEFAULT '[]',
  missing         jsonb NOT NULL DEFAULT '[]',
  self_corrected  boolean NOT NULL DEFAULT false,
  engine_mode     text NOT NULL CHECK (engine_mode IN ('RULES', 'LIVE', 'REPLAY')),
  engine_version  text NOT NULL,
  rule_version    text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (session_id, concept_id, follow_up),
  UNIQUE (id, household_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE
);

GRANT SELECT, INSERT, UPDATE, DELETE ON app.oral_evidence TO passo_core;
ALTER TABLE app.oral_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.oral_evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.oral_evidence TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

-- «Elimina tutti i miei dati» (0020) comprende anche le prove del confronto. Il resto è invariato.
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
    'app.oral_evidence', 'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
