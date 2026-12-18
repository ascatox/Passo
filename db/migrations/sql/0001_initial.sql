-- Passo · Sprint 1 · schema iniziale
-- Alembic è l'unica autorità sulle migrazioni. Questo file è eseguito da
-- db/migrations/versions/0001_initial.py dal ruolo di migrazione (postgres).
-- Ruoli runtime: passo_core (API) e passo_worker (coda). Non possiedono tabelle,
-- non hanno BYPASSRLS, e vedono solo ciò che le policy e le funzioni concedono.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pgmq;
-- Lo script di estensione di pgmq lascia search_path vuoto nella sessione: lo ripristiniamo.
RESET search_path;

CREATE SCHEMA app;
CREATE SCHEMA ingest;
CREATE SCHEMA lab;

-- S1-09: nessun privilegio implicito a PUBLIC (né quindi ad anon/authenticated).
REVOKE ALL ON SCHEMA app, ingest, lab FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA app, ingest, lab REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA app, ingest, lab REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA app, ingest, lab REVOKE ALL ON SEQUENCES FROM PUBLIC;

-- Contesto di famiglia: impostato con set_config(..., true), locale alla transazione.
CREATE FUNCTION app.current_household() RETURNS uuid
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
  SELECT nullif(current_setting('passo.household_id', true), '')::uuid
$$;

-- ---------------------------------------------------------------- app -------

CREATE TABLE app.household (
  id         uuid PRIMARY KEY,
  slug       text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9-]{1,40}$'),
  label      text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app.actor (
  id         uuid PRIMARY KEY,
  handle     text NOT NULL UNIQUE CHECK (handle ~ '^[a-z0-9-]{1,40}$'),
  label      text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app.member (
  household_id uuid NOT NULL REFERENCES app.household(id),
  actor_id     uuid NOT NULL REFERENCES app.actor(id),
  created_at   timestamptz NOT NULL DEFAULT now(),
  revoked_at   timestamptz,
  PRIMARY KEY (household_id, actor_id)
);
-- Nello Sprint 1 un attore appartiene a una sola famiglia attiva.
CREATE UNIQUE INDEX member_one_active_household ON app.member(actor_id) WHERE revoked_at IS NULL;

-- ---------------------------------------------------------------- lab -------

CREATE TABLE lab.synthetic_catalog (
  id          text PRIMARY KEY CHECK (id ~ '^case_[a-z0-9]{4,16}$'),
  label       text NOT NULL,
  file_name   text NOT NULL CHECK (file_name ~ '^[A-Za-z0-9_-]{1,40}\.png$'),
  mime        text NOT NULL CHECK (mime = 'image/png'),
  page_count  int  NOT NULL CHECK (page_count BETWEEN 1 AND 20),
  sha256      text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  received_on date NOT NULL,             -- S1-11: mai dall'orologio di sistema
  transcript  text NOT NULL CHECK (transcript ~ '^[A-Za-z0-9_-]{1,40}\.txt$'),
  expected    text NOT NULL CHECK (expected ~ '^[A-Za-z0-9_.-]{1,60}\.json$')
);

-- -------------------------------------------------------------- ingest ------

CREATE TABLE ingest.source (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES app.household(id),
  catalog_id   text NOT NULL REFERENCES lab.synthetic_catalog(id),
  sha256       text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (household_id, sha256),
  UNIQUE (id, household_id)
);

CREATE TABLE lab.import_trial (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id          uuid NOT NULL REFERENCES app.household(id),
  catalog_id            text NOT NULL REFERENCES lab.synthetic_catalog(id),
  method                text NOT NULL CHECK (method IN ('MANUAL', 'ASSISTED')),
  mode                  text NOT NULL CHECK (mode IN ('MANUAL', 'REPLAY', 'LIVE')),
  order_index           int  NOT NULL,
  started_at            timestamptz NOT NULL DEFAULT now(),
  ended_at              timestamptz,
  duration_active_ms    bigint,
  duration_wall_ms      bigint,
  corrections           int,
  omissions             int,
  invented              int,
  correct_confirmations int,
  attempts              int NOT NULL DEFAULT 0,
  cost_eur              numeric(10, 4),
  cost_known            boolean NOT NULL DEFAULT true,
  outcome               text,
  method_switched       boolean NOT NULL DEFAULT false,
  transcript_opened     boolean NOT NULL DEFAULT false,
  preexisting_result    boolean NOT NULL DEFAULT false,
  exclusion_reason      text,
  UNIQUE (id, household_id)
);

CREATE TABLE ingest.import_job (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id        uuid NOT NULL REFERENCES app.household(id),
  source_id           uuid NOT NULL,
  trial_id            uuid,
  previous_job_id     uuid REFERENCES ingest.import_job(id),
  status              text NOT NULL DEFAULT 'QUEUED'
                      CHECK (status IN ('QUEUED', 'RUNNING', 'READY', 'FAILED', 'CANCELLED')),
  error_code          text,
  idempotency_key     text NOT NULL,
  request_fingerprint text NOT NULL,
  current_attempt     int  NOT NULL DEFAULT 0,
  deadline_at         timestamptz NOT NULL,      -- S1-03: inferiore ai 90 s del polling
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  finished_at         timestamptz,
  UNIQUE (id, household_id),
  FOREIGN KEY (source_id, household_id) REFERENCES ingest.source(id, household_id),
  FOREIGN KEY (trial_id, household_id) REFERENCES lab.import_trial(id, household_id)
);
-- S1-02: un solo job attivo e un solo job riuscito per fonte, anche con chiavi diverse.
CREATE UNIQUE INDEX import_job_one_active ON ingest.import_job(source_id) WHERE status IN ('QUEUED', 'RUNNING');
CREATE UNIQUE INDEX import_job_one_ready  ON ingest.import_job(source_id) WHERE status = 'READY';

CREATE TABLE ingest.job_attempt (
  job_id       uuid NOT NULL,
  household_id uuid NOT NULL,
  attempt_no   int  NOT NULL CHECK (attempt_no >= 1),
  token        uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
  started_at   timestamptz NOT NULL DEFAULT now(),
  deadline_at  timestamptz NOT NULL,             -- S1-04: = inizio + vt della coda
  finished_at  timestamptz,
  mode         text NOT NULL DEFAULT 'REPLAY' CHECK (mode IN ('REPLAY', 'LIVE')),
  outcome      text NOT NULL DEFAULT 'RUNNING'
               CHECK (outcome IN ('RUNNING', 'OK', 'TIMEOUT', 'INVALID_RESPONSE', 'BUDGET_EXCEEDED',
                                  'AI_UNAVAILABLE', 'ABANDONED', 'CANCELLED')),
  latency_ms   int,
  cost_known   boolean NOT NULL DEFAULT false,   -- mai presumere costo zero se l'esito è incerto
  cost_eur     numeric(10, 4),
  PRIMARY KEY (job_id, attempt_no),
  FOREIGN KEY (job_id, household_id) REFERENCES ingest.import_job(id, household_id)
);
CREATE UNIQUE INDEX job_attempt_one_running ON ingest.job_attempt(job_id) WHERE outcome = 'RUNNING';

CREATE TABLE ingest.draft (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES app.household(id),
  origin       text NOT NULL CHECK (origin IN ('AI', 'MANUAL')),
  source_id    uuid,
  job_id       uuid,
  trial_id     uuid,
  slot         int CHECK (slot BETWEEN 0 AND 19),
  fields       jsonb NOT NULL DEFAULT '{}'::jsonb,
  provenance   jsonb NOT NULL DEFAULT '{}'::jsonb,
  sources      jsonb NOT NULL DEFAULT '{}'::jsonb,
  issues       text[] NOT NULL DEFAULT '{}',
  version      int  NOT NULL DEFAULT 1 CHECK (version >= 1),
  status       text NOT NULL DEFAULT 'TO_CONFIRM' CHECK (status IN ('TO_CONFIRM', 'CONFIRMED', 'DISCARDED')),
  deferred_at  timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, household_id),
  UNIQUE (job_id, slot),
  CHECK ((origin = 'AI') = (job_id IS NOT NULL AND slot IS NOT NULL)),
  FOREIGN KEY (source_id, household_id) REFERENCES ingest.source(id, household_id),
  FOREIGN KEY (job_id, household_id) REFERENCES ingest.import_job(id, household_id),
  FOREIGN KEY (trial_id, household_id) REFERENCES lab.import_trial(id, household_id)
);

-- S1-14: una riga per ogni modifica salvata di un campo; had_value distingue le correzioni.
CREATE TABLE ingest.draft_change (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  household_id uuid NOT NULL,
  draft_id     uuid NOT NULL,
  field        text NOT NULL CHECK (field IN ('kind', 'subject', 'title', 'due', 'pages', 'exercises')),
  had_value    boolean NOT NULL,
  at           timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (draft_id, household_id) REFERENCES ingest.draft(id, household_id)
);

-- Idempotency-Key per famiglia e operazione. La risposta è salvata nella stessa transazione.
CREATE TABLE ingest.idempotency (
  household_id uuid NOT NULL REFERENCES app.household(id),
  operation    text NOT NULL,
  key          text NOT NULL CHECK (length(key) BETWEEN 8 AND 200),
  fingerprint  text NOT NULL,
  status_code  int,
  response     jsonb,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (household_id, operation, key)
);

CREATE TABLE app.commitment (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL REFERENCES app.household(id),
  draft_id     uuid NOT NULL UNIQUE,               -- un solo impegno per bozza
  kind         text NOT NULL CHECK (kind IN ('EXAM', 'HOMEWORK', 'STUDY', 'OTHER')),
  subject      text NOT NULL,
  title        text NOT NULL,
  due_kind     text NOT NULL CHECK (due_kind IN ('KNOWN', 'NONE')),
  due_date     date,
  due_time     text,
  pages_from   int,
  pages_to     int,
  exercises    text[],
  created_at   timestamptz NOT NULL DEFAULT now(),
  CHECK ((due_kind = 'KNOWN') = (due_date IS NOT NULL)),
  CHECK (due_kind = 'KNOWN' OR due_time IS NULL),
  FOREIGN KEY (draft_id, household_id) REFERENCES ingest.draft(id, household_id)
);

-- ------------------------------------------------------------- ruoli --------

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'passo_core') THEN
    CREATE ROLE passo_core LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'passo_worker') THEN
    CREATE ROLE passo_worker LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END $$;
ALTER ROLE passo_core NOBYPASSRLS;
ALTER ROLE passo_worker NOBYPASSRLS;

GRANT USAGE ON SCHEMA app, ingest, lab TO passo_core;
GRANT USAGE ON SCHEMA ingest TO passo_worker;

GRANT SELECT ON lab.synthetic_catalog TO passo_core;
GRANT SELECT, INSERT, UPDATE ON ingest.source, ingest.import_job, ingest.job_attempt, ingest.draft,
  ingest.idempotency, lab.import_trial, app.commitment TO passo_core;
GRANT SELECT, INSERT ON ingest.draft_change TO passo_core;
-- app.household, app.actor e app.member non sono leggibili dal core: solo tramite funzioni.

-- ---------------------------------------------------------------- RLS -------

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ingest.source', 'ingest.import_job', 'ingest.job_attempt', 'ingest.draft',
                           'ingest.draft_change', 'ingest.idempotency', 'lab.import_trial', 'app.commitment']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;

ALTER TABLE app.household ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.household FORCE ROW LEVEL SECURITY;
ALTER TABLE app.actor ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.actor FORCE ROW LEVEL SECURITY;
ALTER TABLE app.member ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.member FORCE ROW LEVEL SECURITY;
ALTER TABLE lab.synthetic_catalog ENABLE ROW LEVEL SECURITY;
CREATE POLICY catalog_read ON lab.synthetic_catalog FOR SELECT TO passo_core USING (true);

-- La coda: nessun ruolo runtime tocca le tabelle pgmq direttamente.
SELECT pgmq.create('import_jobs');
RESET search_path;

-- ------------------------------------------------------------ funzioni ------

-- Membership a partire dall'identità verificata (sub del token). Restituisce la
-- famiglia attiva oppure nessuna riga. Mai una famiglia fornita dal client.
CREATE FUNCTION app.resolve_membership(p_actor text)
RETURNS TABLE (household_id uuid, household_label text, actor_known boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT m.household_id, h.label, true
    FROM app.actor a
    JOIN app.member m ON m.actor_id = a.id AND m.revoked_at IS NULL
    JOIN app.household h ON h.id = m.household_id
   WHERE a.handle = p_actor
  UNION ALL
  SELECT NULL::uuid, NULL::text, true
    FROM app.actor a
   WHERE a.handle = p_actor
     AND NOT EXISTS (SELECT 1 FROM app.member m WHERE m.actor_id = a.id AND m.revoked_at IS NULL)
$$;

-- S1-01: il core risolve la famiglia di un job interno solo con un token di tentativo esistente.
CREATE FUNCTION ingest.job_context(p_job_id uuid, p_token uuid)
RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT a.household_id FROM ingest.job_attempt a WHERE a.job_id = p_job_id AND a.token = p_token
$$;

-- Accoda il job nella stessa transazione della creazione (chiamata dal core).
CREATE FUNCTION ingest.enqueue_job(p_job_id uuid)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_msg bigint;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ingest.import_job j
                  WHERE j.id = p_job_id AND j.household_id = app.current_household()
                    AND j.status = 'QUEUED') THEN
    RAISE EXCEPTION 'job non accodabile' USING ERRCODE = 'P0002';
  END IF;
  SELECT pgmq.send('import_jobs', jsonb_build_object('job_id', p_job_id)) INTO v_msg;
  RETURN v_msg;
END $$;

-- Worker: lettura della coda. Restituisce solo l'id del job, mai dati di famiglia.
CREATE FUNCTION ingest.worker_read(p_vt int, p_qty int)
RETURNS TABLE (msg_id bigint, read_ct int, job_id uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT r.msg_id, r.read_ct, (r.message ->> 'job_id')::uuid
    FROM pgmq.read('import_jobs', greatest(p_vt, 1), least(greatest(p_qty, 1), 10)) r
$$;

CREATE FUNCTION ingest.worker_archive(p_msg_id bigint)
RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT pgmq.archive('import_jobs', p_msg_id)
$$;

CREATE FUNCTION ingest.worker_delay(p_msg_id bigint, p_seconds int)
RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT FROM pgmq.set_vt('import_jobs', p_msg_id, greatest(p_seconds, 0))
$$;

-- Worker: presa in carico circoscritta (S1-04).
-- CLAIMED: nuovo tentativo con token e scadenza = now + vt.
-- BUSY: un tentativo valido è ancora in corso (nessuna esecuzione parallela).
-- TERMINAL: job concluso (anche per scadenza o tentativi esauriti): archiviare senza chiamare l'AI.
CREATE FUNCTION ingest.claim_job(p_job_id uuid, p_vt int, p_max_attempts int DEFAULT 3)
RETURNS TABLE (outcome text, attempt_no int, token uuid, job_status text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
#variable_conflict use_column
DECLARE
  j ingest.import_job%ROWTYPE;
  running ingest.job_attempt%ROWTYPE;
  v_token uuid;
BEGIN
  SELECT * INTO j FROM ingest.import_job WHERE id = p_job_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN QUERY SELECT 'TERMINAL'::text, NULL::int, NULL::uuid, 'MISSING'::text;
    RETURN;
  END IF;
  IF j.status IN ('READY', 'FAILED', 'CANCELLED') THEN
    RETURN QUERY SELECT 'TERMINAL'::text, j.current_attempt, NULL::uuid, j.status;
    RETURN;
  END IF;

  SELECT * INTO running FROM ingest.job_attempt a
   WHERE a.job_id = j.id AND a.outcome = 'RUNNING' FOR UPDATE;
  IF FOUND THEN
    IF running.deadline_at > now() THEN
      RETURN QUERY SELECT 'BUSY'::text, running.attempt_no, NULL::uuid, j.status;
      RETURN;
    END IF;
    UPDATE ingest.job_attempt SET outcome = 'ABANDONED', finished_at = now(), cost_known = false
     WHERE job_id = j.id AND job_attempt.attempt_no = running.attempt_no;
  END IF;

  IF now() >= j.deadline_at OR j.current_attempt >= p_max_attempts THEN
    UPDATE ingest.import_job
       SET status = 'FAILED',
           error_code = CASE WHEN now() >= j.deadline_at THEN 'DEADLINE_EXCEEDED' ELSE 'MAX_ATTEMPTS' END,
           updated_at = now(), finished_at = now()
     WHERE id = j.id;
    RETURN QUERY SELECT 'TERMINAL'::text, j.current_attempt, NULL::uuid, 'FAILED'::text;
    RETURN;
  END IF;

  INSERT INTO ingest.job_attempt (job_id, household_id, attempt_no, deadline_at)
  VALUES (j.id, j.household_id, j.current_attempt + 1, now() + make_interval(secs => greatest(p_vt, 1)))
  RETURNING job_attempt.token INTO v_token;
  UPDATE ingest.import_job SET status = 'RUNNING', current_attempt = j.current_attempt + 1, updated_at = now()
   WHERE id = j.id;
  RETURN QUERY SELECT 'CLAIMED'::text, j.current_attempt + 1, v_token, 'RUNNING'::text;
END $$;

-- Prontezza del worker: esiste lo schema? (i servizi partono anche prima della migrazione)
CREATE FUNCTION ingest.worker_ready() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ SELECT true $$;

REVOKE ALL ON FUNCTION app.resolve_membership(text), ingest.job_context(uuid, uuid), ingest.enqueue_job(uuid),
  ingest.worker_read(int, int), ingest.worker_archive(bigint), ingest.worker_delay(bigint, int),
  ingest.claim_job(uuid, int, int), ingest.worker_ready(), app.current_household() FROM PUBLIC;

GRANT EXECUTE ON FUNCTION app.current_household() TO passo_core;
GRANT EXECUTE ON FUNCTION app.resolve_membership(text), ingest.job_context(uuid, uuid), ingest.enqueue_job(uuid)
  TO passo_core;
GRANT EXECUTE ON FUNCTION ingest.worker_read(int, int), ingest.worker_archive(bigint), ingest.worker_delay(bigint, int),
  ingest.claim_job(uuid, int, int), ingest.worker_ready() TO passo_worker;
