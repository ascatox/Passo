-- CR-002 I3.2 · Inserimento manuale reale: attività create da zero, modificabili ed eliminabili.
-- Un'attività manuale è un impegno (app.commitment) con la sua bozza MANUAL già confermata: stesso percorso di
-- agenda, preparazione delle verifiche e planner, senza AI, catalogo o esempi.

-- «Data da comunicare» (UNKNOWN) è distinta da «Senza scadenza» (NONE): resta in agenda ma il planner non la usa.
ALTER TABLE app.commitment DROP CONSTRAINT commitment_due_kind_check;
ALTER TABLE app.commitment ADD CONSTRAINT commitment_due_kind_check CHECK (due_kind IN ('KNOWN', 'UNKNOWN', 'NONE'));

-- Tipo di attività più preciso del kind: verifica scritta o interrogazione (EXAM), progetto o ricerca (HOMEWORK).
ALTER TABLE app.commitment
  ADD COLUMN variant      text CHECK (variant IN ('WRITTEN', 'ORAL', 'PROJECT')),
  ADD COLUMN topic        text CHECK (length(topic) BETWEEN 1 AND 200),
  ADD COLUMN estimate_min int  CHECK (estimate_min BETWEEN 5 AND 600),
  ADD COLUMN notes        text CHECK (length(notes) BETWEEN 1 AND 1000),
  ADD COLUMN deleted_at   timestamptz,
  ADD CONSTRAINT commitment_variant_kind CHECK (
    variant IS NULL OR (variant IN ('WRITTEN', 'ORAL') AND kind = 'EXAM') OR (variant = 'PROJECT' AND kind = 'HOMEWORK'));

-- Eliminazione con conferma: l'impegno esce da agenda e planner (DELETED), la riga resta per i piani già fatti.
ALTER TABLE app.commitment DROP CONSTRAINT commitment_status_check;
ALTER TABLE app.commitment ADD CONSTRAINT commitment_status_check CHECK (status IN ('ACTIVE', 'MERGED', 'DELETED'));
ALTER TABLE app.commitment ADD CONSTRAINT commitment_deleted_consistent
  CHECK ((status = 'DELETED') = (deleted_at IS NOT NULL));

-- Cambiare tipo o data di una verifica, o eliminarla, toglie la sua preparazione.
GRANT DELETE ON app.work_item TO passo_core;
