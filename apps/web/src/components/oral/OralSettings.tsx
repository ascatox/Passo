import { useEffect, useState } from "react";
import { oralApi } from "../../lib/oral/api";

/**
 * CR-004 O7: gli strumenti consentiti mentre si ripete. Si sceglie e basta, senza dire perché. Se la funzione è spenta
 * o manca la migrazione il server risponde 404 e qui non compare niente.
 */
export function OralSettings({ profileId }: { profileId: string }) {
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    void oralApi.settings(profileId).then((s) => live && setAllowed(s.mapAllowed)).catch(() => undefined);
    return () => { live = false; };
  }, [profileId]);
  if (allowed === null) return null;
  return (
    <section className="card" aria-labelledby="oral-settings-title" data-testid="oral-settings">
      <h2 id="oral-settings-title">Ripeti con Passo</h2>
      <label className="check">
        <input type="checkbox" checked={allowed} onChange={(e) => {
          const next = e.target.checked;
          setAllowed(next);
          setMessage(null);
          void oralApi.putSettings(profileId, next).then(() => setMessage("Preferenza salvata."))
            .catch(() => { setAllowed(!next); setMessage("Non sono riuscito a salvare. Riprova."); });
        }} />
        <span>Posso usare una mappa mentre ripeto</span>
      </label>
      <p className="hint">In «Aiutami a ripetere» la puoi guardare prima di iniziare. Non conta come aiuto.</p>
      {message && <p role="status">{message}</p>}
    </section>
  );
}
