-- CR-003 I8 · tentativi. Come le note, i tentativi si ricavano dagli eventi della sessione (ATTEMPT_SAVED) e questa
-- tabella è una proiezione riscritta a ogni ricalcolo: un doppio invio o una rettifica non contano due volte, e ogni
-- versione della risposta resta negli eventi. Le sessioni già concluse restano senza tentativi.
ALTER TABLE app.session_event DROP CONSTRAINT session_event_type_check;
ALTER TABLE app.session_event ADD CONSTRAINT session_event_type_check CHECK (type IN (
  'PAUSE', 'RESUME', 'HEARTBEAT', 'STEP_DONE', 'HELP_OPENED', 'HELP_CLOSED', 'NOTE_SAVED', 'NOTE_DELETED', 'FINISH',
  'ATTEMPT_SAVED'));

CREATE TABLE app.attempt (
  id               uuid NOT NULL,
  household_id     uuid NOT NULL,
  session_id       uuid NOT NULL,
  ordinal          int  NOT NULL CHECK (ordinal >= 1),
  content_version  text NOT NULL,
  at               timestamptz NOT NULL,
  time_zone        text NOT NULL,
  local_date       date NOT NULL,
  answer           text CHECK (length(answer) BETWEEN 1 AND 60),
  normalized       text,
  outcome          text NOT NULL CHECK (outcome IN ('CORRECT', 'PARTIAL', 'WRONG', 'NOT_ASSESSED')),
  assessed_by      text CHECK (assessed_by IN ('RUBRIC', 'SELF')),
  issue            text CHECK (issue IN ('NUMBER_UNREADABLE', 'UNIT_MISSING', 'UNIT_UNKNOWN', 'UNIT_INCOMPATIBLE')),
  autonomy         text NOT NULL CHECK (autonomy IN ('ALONE', 'ALLOWED_TOOLS', 'WITH_HINT', 'GUIDED', 'UNKNOWN')),
  to_clarify       boolean NOT NULL,
  tools            text[] NOT NULL,
  used_helps       jsonb NOT NULL,
  helped_by_person boolean NOT NULL,
  revisions        int NOT NULL CHECK (revisions >= 0),
  PRIMARY KEY (session_id, id),
  CHECK ((outcome = 'NOT_ASSESSED') = (assessed_by IS NULL)),
  -- La cascata copre anche «Elimina tutti i miei dati» (0013, 0015), che cancella le sessioni.
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);
GRANT SELECT, INSERT, DELETE ON app.attempt TO passo_core;
ALTER TABLE app.attempt ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.attempt FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.attempt TO passo_core
  USING (household_id = app.current_household()) WITH CHECK (household_id = app.current_household());
