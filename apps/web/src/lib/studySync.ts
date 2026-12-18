/**
 * Coda degli eventi di sessione (B14). Ogni azione si salva prima sul dispositivo, poi parte verso il core.
 * Il server deduplica per eventId: un nuovo invio dopo un errore di rete non crea doppioni.
 */
import { api, ApiError } from "../api/client";
import type { SessionEventIn, SessionEventsResult, SessionView } from "../api/types";
import { newKey } from "./ids";
import { offlineStore, type Store } from "./offline";

const BATCH = 200;

export const sessionKey = (userId: string) => `session:${userId}`;

let recording: Promise<unknown> = Promise.resolve();

/** Salva un evento in coda. Le registrazioni sono in fila, così il contatore non si ripete. */
export function record(userId: string, sessionId: string, e: Omit<SessionEventIn, "eventId" | "seq" | "at">,
  store: Store = offlineStore(), now?: Date): Promise<SessionEventIn> {
  const next = recording.then(() => doRecord(userId, sessionId, e, store, now ?? new Date()));
  recording = next.catch(() => undefined);
  return next;
}

async function doRecord(userId: string, sessionId: string, e: Omit<SessionEventIn, "eventId" | "seq" | "at">,
  store: Store, now: Date): Promise<SessionEventIn> {
  const seqKey = `seq:${sessionId}`;
  const seq = ((await store.get<number>(seqKey)) ?? 0) + 1;
  await store.set(seqKey, seq);
  const event: SessionEventIn = { ...e, eventId: newKey(), seq, at: now.toISOString() };
  await store.enqueue({ eventId: event.eventId, userId, sessionId, event });
  return event;
}

/**
 * La copia del server sostituisce quella in cache se è più avanti. Una revisione più alta vince sempre: il server
 * ha tolto dati derivati da una fonte eliminata (B19), e la cache non deve conservarli.
 */
export function newer(incoming: SessionView, cached: SessionView): boolean {
  const ri = incoming.revision ?? 0;
  const rc = cached.revision ?? 0;
  return ri !== rc ? ri > rc : incoming.events >= cached.events;
}

export interface FlushResult { offline: boolean; pending: number; session: SessionView | null }

let tail: Promise<unknown> = Promise.resolve();

/**
 * Invia la coda dell'utente; si ferma al primo errore di rete. Gli invii sono in fila: uno chiesto mentre un altro
 * è in corso parte subito dopo e include anche gli eventi registrati nel frattempo.
 */
export function flush(userId: string, opts: { keepalive?: boolean; store?: Store } = {}): Promise<FlushResult> {
  const next = tail.then(() => doFlush(userId, opts.store ?? offlineStore(), !!opts.keepalive));
  tail = next.catch(() => undefined);
  return next;
}

async function doFlush(userId: string, store: Store, keepalive: boolean): Promise<FlushResult> {
  let session: SessionView | null = null;
  let offline = false;
  const all = await store.queued(userId);
  const bySession = new Map<string, typeof all>();
  for (const q of all) bySession.set(q.sessionId, [...(bySession.get(q.sessionId) ?? []), q]);
  for (const [sessionId, items] of bySession) {
    items.sort((a, b) => a.event.seq - b.event.seq);
    for (let i = 0; i < items.length && !offline; i += BATCH) {
      const chunk = items.slice(i, i + BATCH);
      try {
        const r = await api<SessionEventsResult>(`/v1/sessions/${sessionId}/events`,
          { method: "POST", body: { events: chunk.map((q) => q.event) }, keepalive });
        session = r.session;
        await store.dequeue(chunk.map((q) => q.eventId));
      } catch (err) {
        if (err instanceof ApiError && (err.status === 404 || err.status === 422)) {
          // Sessione non più accessibile o eventi rifiutati: non passeranno mai, non bloccano il resto.
          await store.dequeue(chunk.map((q) => q.eventId));
        } else {
          offline = true; // rete assente, core irraggiungibile o accesso scaduto: si riprova più tardi
        }
      }
    }
  }
  if (session) {
    const cached = await store.get<SessionView>(sessionKey(userId));
    if (!cached || (cached.id === session.id && newer(session, cached))) {
      await store.set(sessionKey(userId), session);
    }
  }
  return { offline, pending: (await store.queued(userId)).length, session };
}
