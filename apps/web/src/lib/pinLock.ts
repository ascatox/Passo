// Fase 7a · PIN del dispositivo condiviso (architettura v0.2 §3.12). Il PIN lo controlla il core; qui resta solo
// fino a quando note private e domande sono aperte (10 minuti), in memoria: ricaricare la pagina le richiude.
import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { PinUnlocked } from "../api/types";

const until = new Map<string, number>();
const listeners = new Set<() => void>();

function notify() {
  listeners.forEach((l) => l());
}

export function isUnlocked(profileId: string, now = Date.now()): boolean {
  return (until.get(profileId) ?? 0) > now;
}

export function lockAll(): void {
  until.clear();
  notify();
}

export function markUnlocked(profileId: string, untilMs: number): void {
  until.set(profileId, untilMs);
  notify();
}

/** Messaggio per lo studente, oppure null se il PIN è giusto. */
export async function unlock(profileId: string, pin: string): Promise<string | null> {
  try {
    const r = await api<PinUnlocked>(`/v1/profiles/${profileId}/pin/unlock`, { method: "POST", body: { pin } });
    markUnlocked(profileId, Date.parse(r.unlockedUntil));
    return null;
  } catch (err) {
    if (err instanceof ApiError && err.problem.code === "PIN_WRONG") {
      const left = err.problem.attemptsLeft;
      return left ? `PIN non corretto. Ancora ${left} ${left === 1 ? "tentativo" : "tentativi"} prima di una pausa.`
        : "PIN non corretto.";
    }
    if (err instanceof ApiError && err.problem.code === "PIN_LOCKED") {
      return `Troppi tentativi. Riprova tra ${err.problem.retryAfterMinutes ?? 15} minuti.`;
    }
    if (err instanceof ApiError) return "Non riesco a controllare il PIN. Riprova.";
    return "Per aprire le note serve la rete.";
  }
}

/** true se le note del profilo sono visibili: nessun PIN oppure PIN inserito da meno di 10 minuti. */
export function usePinOpen(profileId: string, hasPin: boolean): boolean {
  const [, tick] = useState(0);
  useEffect(() => {
    const l = () => tick((n) => n + 1);
    listeners.add(l);
    // Richiusura automatica allo scadere dei 10 minuti.
    const timer = setInterval(l, 15_000);
    return () => {
      listeners.delete(l);
      clearInterval(timer);
    };
  }, []);
  return !hasPin || isUnlocked(profileId);
}
