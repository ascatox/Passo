-- Passo · Fase 2 · identità, profilo, disponibilità, agenda e conflitti (B08, B09, B10).
-- Eseguito da db/migrations/versions/0002_identity_agenda.py con il ruolo di migrazione.
-- Stesse regole dello schema iniziale: RLS forzata per famiglia, nessun privilegio a PUBLIC,
-- i ruoli runtime non possiedono tabelle e non hanno BYPASSRLS.

-- ------------------------------------------------------------- identità -----

-- B08: l'identità è il `sub` del token di Supabase Auth, cioè auth.users.id. In questo schema
-- app.actor.id coincide con quell'id (nessuna chiave esterna verso auth: schema gestito da Supabase).
-- Il seed crea gli utenti in Supabase Auth con gli stessi id fissi degli attori.
CREATE FUNCTION app.resolve_member(p_user uuid)
RETURNS TABLE (household_id uuid, household_label text, actor_handle text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT m.household_id, h.label, a.handle
    FROM app.actor a
    JOIN app.member m ON m.actor_id = a.id AND m.revoked_at IS NULL
    JOIN app.household h ON h.id = m.household_id
   WHERE a.id = p_user
$$;

-- L'identità demo dello Sprint 1 (POST /dev/login, handle) è sostituita dal login Supabase.
DROP FUNCTION app.resolve_membership(text);

-- ------------------------------------------------------- profilo (B09) ------

-- RF01: nessun nome reale, nessuna diagnosi. Solo uno pseudonimo e preferenze.
CREATE TABLE app.student_profile (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id         uuid NOT NULL REFERENCES app.household(id),
  alias                text NOT NULL CHECK (length(btrim(alias)) BETWEEN 1 AND 40),
  block_minutes        int  NOT NULL DEFAULT 25 CHECK (block_minutes BETWEEN 10 AND 60),
  break_minutes        int  NOT NULL DEFAULT 5  CHECK (break_minutes BETWEEN 3 AND 20),
  text_size            text NOT NULL DEFAULT 'NORMAL' CHECK (text_size IN ('NORMAL', 'LARGE', 'XLARGE')),
  show_timer           boolean NOT NULL DEFAULT true,
  show_progress        boolean NOT NULL DEFAULT true,
  version              int  NOT NULL DEFAULT 1 CHECK (version >= 1),
  availability_version int  NOT NULL DEFAULT 1 CHECK (availability_version >= 1),
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, household_id)
);

-- Disponibilità: settimanale (weekday 1 = lunedì … 7 = domenica) o eccezione su una data.
-- Nessuna disponibilità presunta: senza righe il profilo non ha tempo disponibile.
CREATE TABLE app.availability (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL,
  profile_id   uuid NOT NULL,
  weekday      smallint CHECK (weekday BETWEEN 1 AND 7),
  on_date      date,
  start_time   time NOT NULL,
  end_time     time NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('AVAILABLE', 'UNAVAILABLE')),
  CHECK ((weekday IS NULL) <> (on_date IS NULL)),
  CHECK (start_time < end_time),
  FOREIGN KEY (profile_id, household_id) REFERENCES app.student_profile(id, household_id) ON DELETE CASCADE
);
CREATE INDEX availability_profile ON app.availability(profile_id);

-- --------------------------------------------------------- agenda (B10) -----

ALTER TABLE app.commitment
  ADD COLUMN profile_id   uuid,
  ADD COLUMN source_id    uuid,
  ADD COLUMN status       text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'MERGED')),
  ADD COLUMN merged_into  uuid REFERENCES app.commitment(id),
  ADD COLUMN version      int  NOT NULL DEFAULT 1 CHECK (version >= 1),
  ADD COLUMN updated_at   timestamptz NOT NULL DEFAULT now(),
  ADD CONSTRAINT commitment_id_household UNIQUE (id, household_id),
  ADD CONSTRAINT commitment_profile_fk FOREIGN KEY (profile_id, household_id)
      REFERENCES app.student_profile(id, household_id),
  ADD CONSTRAINT commitment_source_fk FOREIGN KEY (source_id, household_id)
      REFERENCES ingest.source(id, household_id),
  ADD CONSTRAINT commitment_merged_consistent CHECK ((status = 'MERGED') = (merged_into IS NOT NULL));

-- Fonte degli impegni già confermati nello Sprint 1.
UPDATE app.commitment c SET source_id = d.source_id FROM ingest.draft d WHERE d.id = c.draft_id;

-- RF03: giorno della verifica distinto dalla preparazione. Regola proposta: entro il giorno prima
-- (DAY_BEFORE), ipotesi modificabile (CUSTOM). Una sola preparazione per impegno in questa fase.
CREATE TABLE app.work_item (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id  uuid NOT NULL,
  commitment_id uuid NOT NULL UNIQUE,
  kind          text NOT NULL DEFAULT 'PREPARATION' CHECK (kind IN ('PREPARATION')),
  deadline      date NOT NULL,
  deadline_rule text NOT NULL CHECK (deadline_rule IN ('DAY_BEFORE', 'CUSTOM')),
  minutes       int CHECK (minutes BETWEEN 5 AND 600),
  version       int NOT NULL DEFAULT 1 CHECK (version >= 1),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (commitment_id, household_id) REFERENCES app.commitment(id, household_id) ON DELETE CASCADE
);

-- T09: due impegni simili di fonti diverse non si fondono mai da soli. Se l'utente dice che sono
-- lo stesso, resta l'impegno confermato per primo e, se le date differiscono, si apre un conflitto
-- che conserva la data già confermata fino alla rettifica esplicita.
CREATE TABLE ingest.conflict (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id        uuid NOT NULL,
  commitment_id       uuid NOT NULL,          -- impegno che resta in agenda
  other_commitment_id uuid NOT NULL,          -- impegno indicato come lo stesso, ora MERGED
  field               text NOT NULL CHECK (field IN ('due')),
  values_json         jsonb NOT NULL,         -- {"kept": Due, "other": Due}
  status              text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RESOLVED')),
  resolution          text CHECK (resolution IN ('KEEP', 'OTHER')),
  created_at          timestamptz NOT NULL DEFAULT now(),
  resolved_at         timestamptz,
  CHECK ((status = 'RESOLVED') = (resolution IS NOT NULL AND resolved_at IS NOT NULL)),
  FOREIGN KEY (commitment_id, household_id) REFERENCES app.commitment(id, household_id),
  FOREIGN KEY (other_commitment_id, household_id) REFERENCES app.commitment(id, household_id)
);
CREATE UNIQUE INDEX conflict_one_open_per_field ON ingest.conflict(commitment_id, field) WHERE status = 'OPEN';

-- «Sono diverse»: coppie che l'utente ha dichiarato distinte, per non riproporle.
CREATE TABLE app.commitment_distinct (
  household_id uuid NOT NULL,
  a_id         uuid NOT NULL,
  b_id         uuid NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (a_id, b_id),
  CHECK (a_id < b_id),
  FOREIGN KEY (a_id, household_id) REFERENCES app.commitment(id, household_id),
  FOREIGN KEY (b_id, household_id) REFERENCES app.commitment(id, household_id)
);

-- ---------------------------------------------------------- permessi --------

GRANT SELECT, INSERT, UPDATE ON app.student_profile TO passo_core;
GRANT SELECT, INSERT, DELETE ON app.availability TO passo_core;
GRANT SELECT, INSERT, UPDATE ON app.work_item, ingest.conflict TO passo_core;
GRANT SELECT, INSERT ON app.commitment_distinct TO passo_core;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.student_profile', 'app.availability', 'app.work_item', 'ingest.conflict',
                           'app.commitment_distinct']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;

REVOKE ALL ON FUNCTION app.resolve_member(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.resolve_member(uuid) TO passo_core;
