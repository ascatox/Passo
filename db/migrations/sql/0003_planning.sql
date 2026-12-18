-- Passo · Fase 3 · pianificazione (B11, B12).
-- Eseguito da db/migrations/versions/0003_planning.py con il ruolo di migrazione.
-- Stesse regole degli schemi precedenti: RLS forzata per famiglia, nessun privilegio a PUBLIC.

-- Un piano è una versione del giorno di un profilo. Nasce PROPOSED; diventa ACTIVE solo con una conferma
-- esplicita (RF04, RF05). Un solo ACTIVE e una sola proposta aperta per profilo e giorno.
CREATE TABLE app.plan (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id     uuid NOT NULL,
  profile_id       uuid NOT NULL,
  day              date NOT NULL,
  kind             text NOT NULL CHECK (kind IN ('DAY', 'REPLAN')),
  status           text NOT NULL DEFAULT 'PROPOSED'
                     CHECK (status IN ('PROPOSED', 'ACTIVE', 'SUPERSEDED', 'REJECTED')),
  version          int  NOT NULL DEFAULT 1 CHECK (version >= 1),   -- cresce a ogni stato effettivo segnato
  based_on_id      uuid,                                             -- piano attivo da cui parte la proposta
  based_on_version int,
  order_mode       text NOT NULL CHECK (order_mode IN ('AUTO', 'AS_GIVEN')),
  inputs_json      jsonb NOT NULL,                                   -- input del planner, per riprodurlo
  inputs_hash      text NOT NULL,
  result_json      jsonb NOT NULL,                                   -- residuo, conflitti, cosa cambia, margine
  created_at       timestamptz NOT NULL DEFAULT now(),
  decided_at       timestamptz,
  UNIQUE (id, household_id),
  CHECK ((based_on_id IS NULL) = (based_on_version IS NULL)),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (based_on_id, household_id) REFERENCES app.plan(id, household_id)
);
CREATE UNIQUE INDEX plan_one_active ON app.plan(profile_id, day) WHERE status = 'ACTIVE';
CREATE UNIQUE INDEX plan_one_proposal ON app.plan(profile_id, day) WHERE status = 'PROPOSED';

-- Blocchi del piano con lo stato effettivo, base della ripianificazione (architettura v0.2 §3.13).
CREATE TABLE app.plan_block (
  plan_id       uuid NOT NULL,
  household_id  uuid NOT NULL,
  seq           int  NOT NULL CHECK (seq >= 1),
  start_time    time NOT NULL,
  end_time      time NOT NULL,
  type          text NOT NULL CHECK (type IN ('WORK', 'BREAK', 'MARGIN', 'PINNED', 'UNAVAILABLE')),
  commitment_id uuid,
  label         text,
  reason        text CHECK (reason IN ('EARLIEST_DEADLINE', 'NO_DEADLINE', 'USER_ORDER')),
  deadline      date,
  state         text NOT NULL DEFAULT 'PENDING' CHECK (state IN ('PENDING', 'IN_PROGRESS', 'DONE', 'SKIPPED')),
  actual_start  time,
  actual_end    time,
  PRIMARY KEY (plan_id, seq),
  CHECK (start_time < end_time),
  CHECK ((type = 'WORK') = (commitment_id IS NOT NULL)),
  CHECK (state = 'PENDING' OR type IN ('WORK', 'BREAK')),
  CHECK (actual_end IS NULL OR actual_start IS NULL OR actual_start < actual_end),
  FOREIGN KEY (plan_id, household_id) REFERENCES app.plan(id, household_id) ON DELETE CASCADE,
  FOREIGN KEY (commitment_id, household_id) REFERENCES app.commitment(id, household_id)
);

GRANT SELECT, INSERT, UPDATE ON app.plan, app.plan_block TO passo_core;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.plan', 'app.plan_block']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;
