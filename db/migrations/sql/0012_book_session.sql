-- Piano UX I4 · «Inizia apre il lavoro giusto». Una sessione può seguire il libro invece di un esercizio del
-- catalogo: i passaggi vengono dai dati confermati dell'impegno del blocco (pagine, esercizi), mai inventati.
ALTER TABLE app.study_session
  ADD COLUMN commitment_id uuid,
  ADD COLUMN book jsonb,
  ADD CONSTRAINT study_session_book_check CHECK ((book IS NULL) = (commitment_id IS NULL)),
  ADD CONSTRAINT study_session_book_plan_check CHECK (book IS NULL OR plan_id IS NOT NULL);
-- Il percorso sul libro aperto e mai usato lascia il posto a un esercizio guidato scelto per lo stesso blocco.
GRANT DELETE ON app.study_session TO passo_core;
