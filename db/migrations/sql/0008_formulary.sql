-- Fase 7a · B20 formulario generato in bozza con approvazione (RF14, T06).
-- Un formulario per richiesta, legato alla sessione di studio e ai soli materiali scelti per quella sessione.
-- Ogni voce cita una pagina di una fonte: eliminando la fonte la voce sparisce (B19, RF11).
CREATE TABLE app.formulary (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id uuid NOT NULL,
  session_id   uuid NOT NULL,
  request_id   uuid NOT NULL UNIQUE,
  status       text NOT NULL CHECK (status IN ('READY', 'NO_SOURCE', 'UNAVAILABLE', 'INVALID', 'SOURCE_DELETED')),
  missing      jsonb NOT NULL DEFAULT '[]',
  dropped      int  NOT NULL DEFAULT 0 CHECK (dropped >= 0),
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, household_id),
  FOREIGN KEY (session_id, household_id) REFERENCES app.study_session(id, household_id) ON DELETE CASCADE
);
CREATE INDEX formulary_by_session ON app.formulary(session_id, created_at);

CREATE TABLE app.formulary_entry (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id   uuid NOT NULL,
  formulary_id   uuid NOT NULL,
  seq            int  NOT NULL CHECK (seq >= 0),
  name           text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  formula        text NOT NULL CHECK (length(formula) BETWEEN 1 AND 120),
  symbols        jsonb NOT NULL DEFAULT '[]',
  source_id      uuid NOT NULL,
  page_index     int  NOT NULL CHECK (page_index >= 0),
  printed_number int,
  quote          text NOT NULL,
  status         text NOT NULL DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED', 'APPROVED', 'REJECTED')),
  edited         boolean NOT NULL DEFAULT false,
  version        int  NOT NULL DEFAULT 1 CHECK (version >= 1),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (formulary_id, seq),
  FOREIGN KEY (formulary_id, household_id) REFERENCES app.formulary(id, household_id) ON DELETE CASCADE
);
CREATE INDEX formulary_entry_source ON app.formulary_entry(source_id);

GRANT SELECT, INSERT ON app.formulary TO passo_core;
GRANT SELECT, INSERT, UPDATE, DELETE ON app.formulary_entry TO passo_core;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.formulary', 'app.formulary_entry']
  LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY household_isolation ON %s TO passo_core '
      'USING (household_id = app.current_household()) '
      'WITH CHECK (household_id = app.current_household())', t);
  END LOOP;
END $$;

-- Consumi AI: anche il formulario ha la sua riga (RN07).
ALTER TABLE lab.ai_usage DROP CONSTRAINT ai_usage_operation_check;
ALTER TABLE lab.ai_usage ADD CONSTRAINT ai_usage_operation_check CHECK (operation IN ('HINT', 'FORMULARY'));
