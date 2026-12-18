/**
 * Archivio sul dispositivo per lo studio offline (B14, architettura v0.2 §3.11): contenuti curati,
 * sessione in corso e coda degli eventi di sessione. Niente agenda, piani o file: quelli restano sul server.
 * IndexedDB quando c'è; altrimenti memoria della scheda (es. test unitari).
 */
import type { SessionEventIn } from "../api/types";

export interface Queued {
  eventId: string;
  userId: string;
  sessionId: string;
  event: SessionEventIn;
}

export interface Store {
  get<T>(key: string): Promise<T | undefined>;
  set(key: string, value: unknown): Promise<void>;
  del(key: string): Promise<void>;
  enqueue(item: Queued): Promise<void>;
  queued(userId: string, sessionId?: string): Promise<Queued[]>;
  dequeue(eventIds: string[]): Promise<void>;
}

export class MemoryStore implements Store {
  kv = new Map<string, unknown>();
  queue = new Map<string, Queued>();
  async get<T>(key: string) { return this.kv.get(key) as T | undefined; }
  async set(key: string, value: unknown) { this.kv.set(key, structuredClone(value)); }
  async del(key: string) { this.kv.delete(key); }
  async enqueue(item: Queued) { this.queue.set(item.eventId, structuredClone(item)); }
  async queued(userId: string, sessionId?: string) {
    return [...this.queue.values()].filter((q) => q.userId === userId && (!sessionId || q.sessionId === sessionId));
  }
  async dequeue(ids: string[]) { ids.forEach((id) => this.queue.delete(id)); }
}

const DB = "passo";

function req<T>(r: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

class IdbStore implements Store {
  private db: Promise<IDBDatabase>;
  constructor() {
    this.db = new Promise((resolve, reject) => {
      const open = indexedDB.open(DB, 1);
      open.onupgradeneeded = () => {
        open.result.createObjectStore("kv");
        open.result.createObjectStore("queue", { keyPath: "eventId" }).createIndex("byUser", "userId");
      };
      open.onsuccess = () => resolve(open.result);
      open.onerror = () => reject(open.error);
    });
  }
  private async tx(store: "kv" | "queue", mode: IDBTransactionMode) {
    return (await this.db).transaction(store, mode).objectStore(store);
  }
  async get<T>(key: string) { return (await req((await this.tx("kv", "readonly")).get(key))) as T | undefined; }
  async set(key: string, value: unknown) { await req((await this.tx("kv", "readwrite")).put(value, key)); }
  async del(key: string) { await req((await this.tx("kv", "readwrite")).delete(key)); }
  async enqueue(item: Queued) { await req((await this.tx("queue", "readwrite")).put(item)); }
  async queued(userId: string, sessionId?: string) {
    const all = (await req((await this.tx("queue", "readonly")).index("byUser").getAll(userId))) as Queued[];
    return all.filter((q) => !sessionId || q.sessionId === sessionId);
  }
  async dequeue(ids: string[]) {
    const s = await this.tx("queue", "readwrite");
    await Promise.all(ids.map((id) => req(s.delete(id))));
  }
}

let store: Store | null = null;

export function offlineStore(): Store {
  store ??= typeof indexedDB === "undefined" ? new MemoryStore() : new IdbStore();
  return store;
}

export function setOfflineStore(s: Store): void {
  store = s;
}
