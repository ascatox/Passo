import { useState } from "react";
import { api } from "../api/client";
import type { SessionEventIn, SessionEventsResult, SessionView } from "../api/types";
import { newKey } from "../lib/ids";
import { FINAL, ofPhase } from "../lib/training";
import { AttemptCard } from "./AttemptCard";

/** Risposta su una prova già finita. Va dritta al server: la proposta si ricalcola lì, quindi serve la rete. */
export function PastAttempt({ session, onSession, onChanged }: {
  session: SessionView;
  onSession: (s: SessionView) => void;
  onChanged: () => void;
}) {
  const [failed, setFailed] = useState(false);
  const act = async (e: Omit<SessionEventIn, "eventId" | "seq" | "at">) => {
    setFailed(false);
    try {
      const event = { ...e, eventId: newKey(), seq: session.events + 1, at: new Date().toISOString() };
      const r = await api<SessionEventsResult>(`/v1/sessions/${session.id}/events`, { method: "POST", body: { events: [event] } });
      onSession(r.session);
      onChanged();
    } catch {
      setFailed(true);
    }
  };
  return (
    <>
      {failed && <p className="notice" role="alert">Non sono riuscito a salvare. Riprova.</p>}
      <AttemptCard local={session.training ? ofPhase(session, FINAL) : session} stepId={session.training ? FINAL : undefined}
        onBook={false} offline={false} act={act} />
    </>
  );
}
