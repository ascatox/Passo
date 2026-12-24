-- CR-004 O5 · Domande e indizi. Le modalità «Aiutami a ripetere» e «Interrogami», i turni del tutor (mai parole dello
-- studente) e gli indizi: richiesta, apertura e uso dichiarato restano separati.
ALTER TABLE app.oral_session DROP CONSTRAINT oral_session_mode_check;
ALTER TABLE app.oral_session ADD CONSTRAINT oral_session_mode_check CHECK (mode IN ('LISTEN', 'COACH', 'ASK'));

ALTER TABLE app.oral_turn
  ADD COLUMN request_id       uuid,                             -- turno del tutor: la richiesta che lo ha creato
  ADD COLUMN skipped          boolean NOT NULL DEFAULT false,   -- domanda saltata
  ADD COLUMN question_turn_id uuid,                             -- turno dello studente: la domanda a cui risponde
  ADD CONSTRAINT oral_turn_question_fk FOREIGN KEY (question_turn_id, household_id)
    REFERENCES app.oral_turn(id, household_id) ON DELETE CASCADE;
CREATE UNIQUE INDEX oral_turn_request ON app.oral_turn (session_id, request_id) WHERE request_id IS NOT NULL;
CREATE UNIQUE INDEX oral_turn_one_answer ON app.oral_turn (question_turn_id) WHERE question_turn_id IS NOT NULL;

CREATE TABLE app.oral_hint (
  id           uuid PRIMARY KEY,
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  turn_id      uuid NOT NULL,      -- la domanda del tutor, oppure il turno dello studente in «Aiutami a ripetere»
  concept_id   text NOT NULL CHECK (length(concept_id) BETWEEN 2 AND 60),
  level        int  NOT NULL CHECK (level BETWEEN 1 AND 3),
  reveals      text NOT NULL CHECK (reveals IN ('CUE', 'PARTIAL', 'SOLUTION')),
  body         text NOT NULL,      -- dal materiale, mai parole dello studente
  request_id   uuid NOT NULL,
  requested_at timestamptz NOT NULL DEFAULT now(),
  opened_at    timestamptz,
  used         text CHECK (used IN ('YES', 'NO')),
  UNIQUE (session_id, request_id),
  UNIQUE (session_id, concept_id, level),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (turn_id, household_id) REFERENCES app.oral_turn(id, household_id) ON DELETE CASCADE
);
CREATE INDEX oral_hint_turn ON app.oral_hint (turn_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON app.oral_hint TO passo_core;
ALTER TABLE app.oral_hint ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.oral_hint FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.oral_hint TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());

-- L'aiuto avuto resta con l'esito conservato, anche quando il testo e gli indizi si eliminano.
ALTER TABLE app.oral_outcome
  ADD COLUMN autonomy text CHECK (autonomy IN ('ALONE', 'ALLOWED_TOOLS', 'WITH_HINT', 'GUIDED', 'UNKNOWN'));

-- «Elimina tutti i miei dati» (0022) comprende anche gli indizi. Il resto è invariato.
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
    'app.oral_hint', 'app.oral_outcome', 'app.oral_evidence', 'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
