-- CR-004 O9 · Trascrizione con un modello esterno: la scelta e la chiave della famiglia. La chiave è cifrata dal core
-- (AES-GCM) prima di arrivare qui; in chiaro restano solo le ultime quattro cifre.
CREATE TABLE app.oral_stt (
  household_id uuid PRIMARY KEY,
  provider     text NOT NULL CHECK (provider IN ('OPENROUTER', 'OPENAI', 'GROQ')),
  model        text NOT NULL CHECK (char_length(model) BETWEEN 1 AND 120),
  key_cipher   bytea NOT NULL,
  key_last4    text NOT NULL CHECK (char_length(key_last4) = 4),
  consent_at   timestamptz NOT NULL,
  consent_user uuid NOT NULL,
  updated_at   timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE, DELETE ON app.oral_stt TO passo_core;
ALTER TABLE app.oral_stt ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.oral_stt FORCE ROW LEVEL SECURITY;
CREATE POLICY household_isolation ON app.oral_stt TO passo_core
  USING (household_id = app.current_household())
  WITH CHECK (household_id = app.current_household());

-- «Elimina tutti i miei dati» (0025) comprende anche la chiave della trascrizione. Il resto è invariato.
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
    'app.oral_stt', 'app.oral_share', 'app.oral_agenda', 'app.oral_result', 'app.oral_pref', 'app.oral_hint', 'app.oral_outcome', 'app.oral_evidence', 'app.oral_concept', 'app.oral_source', 'app.oral_segment', 'app.oral_turn', 'app.oral_session',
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
