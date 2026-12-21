-- Fase 6b · registro della spesa AI nel database (staging sul piano gratuito di Render, senza disco).
-- Il tetto mensile (D2) deve reggere a riavvii e addormentamenti: un solo numero per mese, nessun contenuto.
-- Ruolo dedicato passo_ai: vede solo questa tabella, nessun dato di famiglie.
CREATE SCHEMA IF NOT EXISTS ai;
REVOKE ALL ON SCHEMA ai FROM PUBLIC;

CREATE TABLE ai.spend_month (
  month      text PRIMARY KEY CHECK (month ~ '^[0-9]{4}-[0-9]{2}$'),
  spent_eur  numeric(12, 6) NOT NULL DEFAULT 0 CHECK (spent_eur >= 0),
  updated_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON ai.spend_month FROM PUBLIC;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'passo_ai') THEN
    CREATE ROLE passo_ai LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END $$;
ALTER ROLE passo_ai NOBYPASSRLS;
GRANT USAGE ON SCHEMA ai TO passo_ai;
GRANT SELECT, INSERT, UPDATE ON ai.spend_month TO passo_ai;
