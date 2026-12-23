-- Passo · uscita dalla simulazione: famiglie vere accanto a quelle di prova.
-- Eseguito da db/migrations/versions/0014_real_household.py con il ruolo di migrazione.

-- Le famiglie del seed sono «di prova»: solo lì compaiono la scritta «Ambiente di prova · Simulazione», gli
-- esempi sintetici e il catalogo dei materiali di prova. Una famiglia nuova nasce vera (synthetic = false).
ALTER TABLE app.household ADD COLUMN synthetic boolean NOT NULL DEFAULT false;
UPDATE app.household SET synthetic = true
 WHERE id IN ('00000000-0000-4000-8000-0000000000f1', '00000000-0000-4000-8000-0000000000f2');

-- La risoluzione della membership restituisce anche il tipo di famiglia.
DROP FUNCTION app.resolve_member(uuid);
CREATE FUNCTION app.resolve_member(p_user uuid)
RETURNS TABLE (household_id uuid, household_label text, actor_handle text, household_synthetic boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT m.household_id, h.label, a.handle, h.synthetic
    FROM app.actor a
    JOIN app.member m ON m.actor_id = a.id AND m.revoked_at IS NULL
    JOIN app.household h ON h.id = m.household_id
   WHERE a.id = p_user
$$;
REVOKE ALL ON FUNCTION app.resolve_member(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.resolve_member(uuid) TO passo_core;

-- Prima famiglia di un adulto invitato (l'invito lo controlla il core: PASSO_HOUSEHOLD_INVITES). SECURITY DEFINER
-- perché passo_core non scrive famiglie, attori e membership; crea solo per l'utente del token, mai per altri, e
-- rifiuta se l'utente ha già una famiglia attiva. Nessun dato di esempio: solo famiglia, adulto e un profilo.
CREATE FUNCTION app.create_household(p_user uuid, p_label text, p_alias text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  hid uuid := gen_random_uuid();
  tag text := left(replace(p_user::text, '-', ''), 12);
BEGIN
  IF EXISTS (SELECT 1 FROM app.member m WHERE m.actor_id = p_user AND m.revoked_at IS NULL) THEN
    RAISE EXCEPTION 'famiglia già attiva' USING ERRCODE = 'unique_violation';
  END IF;
  IF length(btrim(coalesce(p_label, ''))) NOT BETWEEN 1 AND 60 THEN
    RAISE EXCEPTION 'nome della famiglia non valido' USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO app.household (id, slug, label, synthetic)
    VALUES (hid, 'fam-' || left(replace(hid::text, '-', ''), 12), btrim(p_label), false);
  INSERT INTO app.actor (id, handle, label) VALUES (p_user, 'adulto-' || tag, 'Adulto')
    ON CONFLICT (id) DO NOTHING;
  INSERT INTO app.member (household_id, actor_id) VALUES (hid, p_user);
  INSERT INTO app.student_profile (household_id, alias) VALUES (hid, btrim(p_alias));
  RETURN hid;
END $$;
REVOKE ALL ON FUNCTION app.create_household(uuid, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.create_household(uuid, text, text) TO passo_core;
