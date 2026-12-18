import { useEffect, useState } from "react";
import { api, getToken, setToken } from "./api/client";
import { Header, PROFILES } from "./components/Header";
import { ImportScreen } from "./components/ImportScreen";

const ACTOR_KEY = "passo.actor";

export function App() {
  const [actor, setActor] = useState(() => sessionStorage.getItem(ACTOR_KEY) ?? PROFILES[0].actor);
  const [household, setHousehold] = useState("");
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setReady(false);
      setFailed(false);
      try {
        // Identità demo emessa dal server (S1-08): il browser non sceglie mai la famiglia.
        if (!getToken() || sessionStorage.getItem(ACTOR_KEY) !== actor) {
          const t = await api<{ token: string; householdLabel: string }>("/dev/login", {
            method: "POST", body: { actor },
          });
          setToken(t.token);
          sessionStorage.setItem(ACTOR_KEY, actor);
        }
        const me = await api<{ householdLabel: string }>("/v1/me");
        if (!cancelled) {
          setHousehold(me.householdLabel);
          setReady(true);
        }
      } catch {
        setToken(null);
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [actor]);

  return (
    <>
      <a className="skip" href="#page-title">Vai al contenuto</a>
      <Header actor={actor} household={household} onActor={setActor} />
      {ready && <ImportScreen key={actor} actor={actor} />}
      {failed && (
        <main className="import">
          <h1 id="page-title">Servizio non disponibile</h1>
          <p className="notice" role="alert">
            Non riesco a raggiungere Passo. Controlla che lo stack sia avviato (make up, make migrate, make seed).
          </p>
        </main>
      )}
    </>
  );
}
