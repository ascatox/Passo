-- CR-004 O1 · «Ripeti con Passo». Prove, turni e segmenti di testo. L'audio non entra mai nel database: di ogni
-- segmento restano solo l'impronta (sha256), il formato e il testo. DISCARDED ed EXPIRED sono lapidi senza contenuti.
CREATE TABLE app.oral_session (
  id             uuid PRIMARY KEY,
  household_id   uuid NOT NULL,
  profile_id     uuid NOT NULL,
  subject        text NOT NULL CHECK (length(subject) <= 80),
  topic          text CHECK (length(topic) <= 200),
  mode           text NOT NULL CHECK (mode IN ('LISTEN')),
  state          text NOT NULL DEFAULT 'OPEN' CHECK (state IN ('OPEN', 'COMPLETED', 'DISCARDED', 'EXPIRED')),
  plan_id        uuid,
  block_seq      int,
  block_label    text,
  active_seconds int  NOT NULL DEFAULT 0 CHECK (active_seconds >= 0),
  revision       int  NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  expires_at     timestamptz NOT NULL,
  keep_until     timestamptz,
  UNIQUE (id, household_id),
  CHECK ((plan_id IS NULL) = (block_seq IS NULL)),
  CHECK (keep_until IS NULL OR state = 'COMPLETED'),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);
CREATE INDEX oral_session_profile ON app.oral_session (profile_id, created_at DESC);

CREATE TABLE app.oral_turn (
  id                 uuid PRIMARY KEY,
  household_id       uuid NOT NULL,
  session_id         uuid NOT NULL,
  ord                int  NOT NULL,
  role               text NOT NULL DEFAULT 'STUDENT' CHECK (role IN ('STUDENT', 'TUTOR')),
  state              text NOT NULL DEFAULT 'OPEN' CHECK (state IN ('OPEN', 'CLOSED', 'CONFIRMED')),
  revision           int  NOT NULL DEFAULT 1,
  confirmed_revision int,
  corrects_turn_id   uuid,
  expected_segments  int,
  UNIQUE (id, household_id),
  UNIQUE (session_id, ord),
  CHECK ((state = 'CONFIRMED') <= (confirmed_revision IS NOT NULL)),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (corrects_turn_id, household_id) REFERENCES app.oral_turn(id, household_id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX oral_turn_one_open ON app.oral_turn (session_id) WHERE state = 'OPEN';

CREATE TABLE app.oral_segment (
  id            uuid PRIMARY KEY,
  household_id  uuid NOT NULL,
  turn_id       uuid NOT NULL,
  ord           int  NOT NULL,
  started_ms    int  NOT NULL DEFAULT 0,
  duration_ms   int  NOT NULL DEFAULT 0,
  mime          text,
  sha256        text,               -- null: testo scritto a mano per il turno intero
  state         text NOT NULL CHECK (state IN ('PENDING', 'RUNNING', 'DONE', 'FAILED', 'MANUAL')),
  error_code    text,
  attempt_token uuid,
  attempt_at    timestamptz,
  text          text CHECK (length(text) <= 40000),
  uncertain     jsonb NOT NULL DEFAULT '[]',
  pieces        jsonb NOT NULL DEFAULT '[]',
  unresolved    boolean NOT NULL DEFAULT false,
  edited        boolean NOT NULL DEFAULT false,
  UNIQUE (turn_id, ord),
  FOREIGN KEY (turn_id, household_id) REFERENCES app.oral_turn(id, household_id) ON DELETE CASCADE
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.oral_session', 'app.oral_turn', 'app.oral_segment']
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

-- Per lo sweeper: solo gli ID delle prove scadute, o con un testo oltre il termine. La pulizia avviene poi con il
-- contesto della famiglia, come il resto.
CREATE FUNCTION app.oral_expired()
RETURNS TABLE (household_id uuid, session_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT s.household_id, s.id FROM app.oral_session s
   WHERE (s.state = 'OPEN' AND s.expires_at <= now()) OR (s.state = 'COMPLETED' AND s.keep_until <= now())
$$;
REVOKE ALL ON FUNCTION app.oral_expired() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.oral_expired() TO passo_core;

-- «Elimina tutti i miei dati» (0018) comprende anche le prove orali. Il resto è invariato.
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
    'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
