import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { SessionView, TrainingOffer } from "../api/types";
import { dayText } from "../lib/attempt";
import { newKey } from "../lib/ids";
import { nowHHMM } from "../lib/plan";
import { leftText, placeText } from "../lib/training";

/**
 * Allenamento proposto dentro Oggi (CR-003 I10). Facoltativo e sotto ai compiti: chi vuole solo fare quelli non deve
 * toccare nulla. «Più tardi» lo riduce a una riga; il piano accettato non cambia in nessun caso.
 */
export function TrainingCard({ profileId, offer, onOffer, onStarted, onAnnounce }: {
  profileId: string;
  offer: TrainingOffer;
  onOffer: (o: TrainingOffer) => void;
  onStarted: () => void;
  onAnnounce: (text: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [why, setWhy] = useState(false);
  const [key] = useState(newKey); // lo stesso a ogni tocco: un doppio invio non crea due sessioni
  // Il pulsante premuto sparisce con la scheda: il focus passa alla riga che la sostituisce.
  const moveFocus = useRef(false);
  useEffect(() => {
    if (!moveFocus.current || offer.status !== "POSTPONED") return;
    moveFocus.current = false;
    document.getElementById("training-later")?.focus();
  }, [offer.status]);
  const path = `/v1/profiles/${profileId}/training/${offer.day}`;

  async function run(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      const code = err instanceof ApiError ? err.problem.code : null;
      if (code === "TRAINING_STALE") {
        onOffer(await api<TrainingOffer>(`${path}?now=${nowHHMM()}`).catch(() => offer));
        setError("La proposta è cambiata: ecco quella aggiornata.");
      } else if (code === "SESSION_OPEN") setError("Hai già un'attività aperta: riprendila o chiudila da Studio.");
      else setError("Non ci sono riuscito. Controlla la rete e riprova.");
    } finally {
      setBusy(false);
    }
  }

  const start = () => run(async () => {
    await api<SessionView>(`${path}/start`, {
      method: "POST", idempotencyKey: `${key}-${offer.exerciseId}`, body: { exerciseId: offer.exerciseId, now: nowHHMM() },
    });
    onStarted();
  });
  const later = () => run(async () => {
    const o = await api<TrainingOffer>(path, { method: "PUT", body: { status: "POSTPONED", now: nowHHMM() } });
    moveFocus.current = true;
    onOffer(o);
    onAnnounce("Va bene. Il piano di oggi resta com'è.");
  });

  if (offer.status === "DONE") {
    const left = leftText(offer);
    return (
      <p className="training-line" data-testid="training" data-status="DONE">
        Allenamento di oggi concluso: {offer.skill?.title}. {left}</p>
    );
  }
  if (offer.status === "NO_TIME") {
    return (
      <p className="training-line" data-testid="training" data-status="NO_TIME">
        Oggi il tempo serve ai compiti: l&apos;allenamento può aspettare
        {offer.suggestedDay ? ` ${dayText(offer.suggestedDay)}` : ""}.</p>
    );
  }
  if (offer.status === "POSTPONED") {
    return (
      <div className="training-line" data-testid="training" data-status="POSTPONED">
        {error && <p className="notice" role="alert">{error}</p>}
        <p id="training-later" tabIndex={-1}>Allenamento rimandato: {offer.skill?.title}.{" "}
          <button type="button" className="link-button" disabled={busy} onClick={() => void start()}>
            Fallo ora ({offer.minutes} minuti)</button></p>
      </div>
    );
  }
  if (offer.status !== "PROPOSED" || !offer.place || !offer.skill) return null;
  return (
    <section className="card training-card" aria-labelledby="training-title" data-testid="training" data-status="PROPOSED">
      <p className="now-kicker">Se ti va, un allenamento</p>
      <h2 id="training-title" tabIndex={-1}>{offer.subject} · {offer.skill.title} · circa {offer.minutes} minuti</h2>
      <p data-testid="training-reason">{offer.reason}</p>
      {error && <p className="notice" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="secondary" disabled={busy} onClick={() => void start()}>
          Inizia<span className="sr-only"> l&apos;allenamento</span></button>
        <button type="button" className="link-button" disabled={busy} onClick={() => void later()}>Più tardi</button>
        <button type="button" className="link-button" aria-expanded={why} aria-controls="training-why"
          onClick={() => setWhy(!why)}>Perché questo esercizio?</button>
      </div>
      <div id="training-why" hidden={!why} data-testid="training-why">
        <p>{offer.basedOn.length === 0 ? "Viene dall'obiettivo che hai scelto in «Cosa sto imparando»."
          : `Ho guardato ${offer.basedOn.length === 1 ? "l'ultima prova" : `${offer.basedOn.length} prove`} su questa abilità. `
            + "Trovi tutto in Studio, in «Cosa sto imparando»."}</p>
        <p>{placeText(offer.place, offer.minutes)}</p>
        <p>Sono un esempio svolto, un esercizio insieme e uno da provare. Puoi fermarti quando vuoi.</p>
      </div>
    </section>
  );
}
