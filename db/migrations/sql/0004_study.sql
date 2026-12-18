-- Passo · Fase 4 · studio (B13, B14, B17).
-- Eseguito da db/migrations/versions/0004_study.py con il ruolo di migrazione.
-- Stesse regole degli schemi precedenti: RLS forzata per famiglia, nessun privilegio a PUBLIC.

-- Sessione di studio: punto di ripresa (RF07). Le colonne di stato sono ricavate dagli eventi
-- (passo_core.domain.study) e riscritte a ogni lotto: la fonte di verità sono gli eventi.
CREATE TABLE app.study_session (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id    uuid NOT NULL,
  profile_id      uuid NOT NULL,
  exercise_id     text NOT NULL,
  plan_id         uuid,
  block_seq       int,
  block_label     text,
  state           text NOT NULL DEFAULT 'ACTIVE' CHECK (state IN ('ACTIVE', 'PAUSED', 'COMPLETED')),
  current_step    text,
  steps_done      text[] NOT NULL DEFAULT '{}',
  opened_helps    jsonb NOT NULL DEFAULT '[]',
  visible_help    jsonb,
  active_seconds  int NOT NULL DEFAULT 0 CHECK (active_seconds >= 0),
  started_at      timestamptz NOT NULL DEFAULT now(),
  last_event_at   timestamptz NOT NULL DEFAULT now(),
  completed_at    timestamptz,
  event_count     int NOT NULL DEFAULT 0,
  UNIQUE (id, household_id),
  CHECK ((plan_id IS NULL) = (block_seq IS NULL)),
  CHECK ((state = 'COMPLETED') = (completed_at IS NOT NULL)),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (plan_id, household_id) REFERENCES app.plan(id, household_id)
);
-- Una sola sessione aperta per profilo: «Riprendi» non ha ambiguità.
CREATE UNIQUE INDEX study_session_one_open ON app.study_session(profile_id) WHERE state <> 'COMPLETED';

-- Eventi della sessione, anche arrivati dalla coda offline (B14). L'id lo genera il client: un nuovo
-- invio dello stesso evento è un duplicato, non un secondo evento.
CREATE TABLE app.session_event (
  event_id      uuid PRIMARY KEY,
  household_id  uuid NOT NULL,
  session_id    uuid NOT NULL,
  seq           int  NOT NULL CHECK (seq >= 0),
  type          text NOT NULL CHECK (type IN ('PAUSE', 'RESUME', 'HEARTBEAT', 'STEP_DONE', 'HELP_OPENED',
                                              'HELP_CLOSED', 'NOTE_SAVED', 'NOTE_DELETED', 'FINISH')),
  at            timestamptz NOT NULL,
  payload       jsonb NOT NULL DEFAULT '{}',
  received_at   timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);
CREATE INDEX session_event_by_session ON app.session_event(session_id, at, seq);

-- Note della sessione: private (mai nel riepilogo senza scelta esplicita) o domande per il tutor.
CREATE TABLE app.note (
  id            uuid NOT NULL,
  household_id  uuid NOT NULL,
  session_id    uuid NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('PRIVATE', 'QUESTION')),
  body          text NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
  updated_at    timestamptz NOT NULL,
  PRIMARY KEY (session_id, id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);

-- Riepilogo selettivo (B17, RF10): istantanea delle sole voci scelte. Nessun invio.
CREATE TABLE app.summary (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id  uuid NOT NULL,
  session_id    uuid NOT NULL,
  audience      text NOT NULL CHECK (audience IN ('FAMILY', 'TUTOR')),
  selected_ids  text[] NOT NULL,
  snapshot_json jsonb NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);

GRANT SELECT, INSERT, UPDATE ON app.study_session TO passo_core;
GRANT SELECT, INSERT ON app.session_event, app.summary TO passo_core;
GRANT SELECT, INSERT, DELETE ON app.note TO passo_core;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.study_session', 'app.session_event', 'app.note', 'app.summary']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;
