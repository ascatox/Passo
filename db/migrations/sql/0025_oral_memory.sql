-- CR-004 O8 · Memoria tra le prove, ripasso in agenda e condivisione. Nessuna frase dello studente né della fonte:
-- titoli, esiti, aiuti e date. Di una condivisione revocata o scaduta resta la riga senza contenuto.
CREATE TABLE app.oral_result (
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  concept_id   text NOT NULL,
  profile_id   uuid NOT NULL,
  subject      text NOT NULL,
  title        text NOT NULL,
  source_sha   text NOT NULL,
  day          date NOT NULL,      -- giorno locale della chiusura
  first_status text NOT NULL CHECK (first_status IN ('EXPOSED', 'PARTIAL', 'CONTRAST', 'NOT_MENTIONED', 'TO_VERIFY')),
  after_status text CHECK (after_status IN ('EXPOSED', 'PARTIAL', 'CONTRAST', 'NOT_MENTIONED', 'TO_VERIFY')),
  autonomy     text CHECK (autonomy IN ('ALONE', 'ALLOWED_TOOLS', 'WITH_HINT', 'GUIDED', 'UNKNOWN')),
  question_id  text,               -- null: risposta libera
  asks         text[] NOT NULL DEFAULT '{}',
  tools        text[] NOT NULL DEFAULT '{}',
  contested    boolean NOT NULL DEFAULT false,
  has_excerpt  boolean NOT NULL DEFAULT false,
  rule_version text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, concept_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);
CREATE INDEX oral_result_profile ON app.oral_result (profile_id, concept_id, day);

CREATE TABLE app.oral_agenda (
  id            uuid PRIMARY KEY,   -- dal client: due conferme, un solo impegno
  household_id  uuid NOT NULL,
  profile_id    uuid NOT NULL,
  session_id    uuid NOT NULL,
  day           date NOT NULL,
  minutes       int  NOT NULL CHECK (minutes BETWEEN 5 AND 60),
  concept_ids   text[] NOT NULL,
  commitment_id uuid NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);
CREATE INDEX oral_agenda_profile ON app.oral_agenda (profile_id, day);

CREATE TABLE app.oral_share (
  id           uuid PRIMARY KEY,
  household_id uuid NOT NULL,
  profile_id   uuid NOT NULL,
  session_id   uuid NOT NULL,
  audience     text NOT NULL CHECK (audience IN ('FAMILY', 'TUTOR')),
  snapshot     jsonb,              -- null dopo la revoca o la scadenza
  expires_at   timestamptz NOT NULL,
  revoked_at   timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (revoked_at IS NULL OR snapshot IS NULL),
  FOREIGN KEY (session_id, household_id) REFERENCES app.oral_session(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.oral_result', 'app.oral_agenda', 'app.oral_share']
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

-- Per lo sweeper: solo gli ID delle condivisioni scadute che hanno ancora un contenuto.
CREATE FUNCTION app.oral_shares_due()
RETURNS TABLE (household_id uuid, share_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT s.household_id, s.id FROM app.oral_share s WHERE s.snapshot IS NOT NULL AND s.expires_at <= now()
$$;
REVOKE ALL ON FUNCTION app.oral_shares_due() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.oral_shares_due() TO passo_core;

ALTER TABLE app.oral_session DROP CONSTRAINT oral_session_mode_check;
ALTER TABLE app.oral_session ADD CONSTRAINT oral_session_mode_check CHECK (mode IN ('LISTEN', 'COACH', 'ASK', 'QUICK'));

-- «Elimina tutti i miei dati» (0024) comprende anche memoria, ripassi e condivisioni. Il resto è invariato.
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
    'app.oral_share', 'app.oral_agenda', 'app.oral_result', 'app.oral_pref', 'app.oral_hint', 'app.oral_outcome', 'app.oral_evidence', 'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
