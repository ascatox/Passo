/**
 * Sessione Supabase Auth (B08). Il web parla con GoTrue sullo stesso percorso di un progetto Supabase
 * (/auth/v1, tramite proxy locale) e conserva la sessione solo per la scheda (sessionStorage).
 * Il core riceve soltanto l'access token: la famiglia la decide il server dalla membership.
 */
import { clearAllDrafts } from "../lib/draftStash";
import { clearAllPlanDrafts } from "../lib/planDraft";
import { lockAll } from "../lib/pinLock";

export interface AuthSession {
  accessToken: string;
  refreshToken: string;
  expiresAt: number; // secondi epoch
  userId: string;
  email: string;
}

const KEY = "passo.auth";
const REFRESH_MARGIN_S = 60;
const listeners = new Set<(s: AuthSession | null) => void>();
let refreshing: Promise<AuthSession | null> | null = null;

export class AuthError extends Error {
  constructor(public readonly kind: "credentials" | "network" | "service") {
    super(kind);
  }
}

export function currentSession(): AuthSession | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as AuthSession) : null;
  } catch {
    return null;
  }
}

function store(s: AuthSession | null): void {
  if (s) sessionStorage.setItem(KEY, JSON.stringify(s));
  else sessionStorage.removeItem(KEY);
  listeners.forEach((fn) => fn(s));
}

export function onSessionChange(fn: (s: AuthSession | null) => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

interface TokenResponse {
  access_token: string;
  refresh_token: string;
  expires_at?: number;
  expires_in: number;
  user: { id: string; email?: string };
}

function fromResponse(t: TokenResponse): AuthSession {
  return {
    accessToken: t.access_token,
    refreshToken: t.refresh_token,
    expiresAt: t.expires_at ?? Math.floor(Date.now() / 1000) + t.expires_in,
    userId: t.user.id,
    email: t.user.email ?? "",
  };
}

async function tokenRequest(grant: "password" | "refresh_token", body: object): Promise<TokenResponse> {
  let res: Response;
  try {
    res = await fetch(`/auth/v1/token?grant_type=${grant}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new AuthError("network");
  }
  if (res.status === 400 || res.status === 401 || res.status === 422) throw new AuthError("credentials");
  if (!res.ok) throw new AuthError("service");
  return (await res.json()) as TokenResponse;
}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  const s = fromResponse(await tokenRequest("password", { email: email.trim(), password }));
  store(s);
  return s;
}

/** Fase 7b: l'adulto conferma con la password prima di una scelta sui dati. Il nuovo token porta l'ora
 * dell'accesso (claim amr), che il core controlla; la sessione resta la stessa persona. */
export async function confirmPassword(password: string): Promise<void> {
  const s = currentSession();
  if (!s?.email) throw new AuthError("credentials");
  await signIn(s.email, password);
}

async function refresh(s: AuthSession): Promise<AuthSession | null> {
  try {
    const next = fromResponse(await tokenRequest("refresh_token", { refresh_token: s.refreshToken }));
    store(next);
    return next;
  } catch (err) {
    if (err instanceof AuthError && err.kind === "credentials") store(null); // sessione chiusa altrove
    return err instanceof AuthError && err.kind === "credentials" ? null : s;
  }
}

/** Access token valido, rinnovato poco prima della scadenza. Una sola richiesta di rinnovo alla volta. */
export async function accessToken(): Promise<string | null> {
  const s = currentSession();
  if (!s) return null;
  if (s.expiresAt - REFRESH_MARGIN_S > Date.now() / 1000) return s.accessToken;
  refreshing ??= refresh(s).finally(() => {
    refreshing = null;
  });
  return (await refreshing)?.accessToken ?? null;
}

export async function signOut(): Promise<void> {
  const s = currentSession();
  store(null);
  clearAllDrafts();
  clearAllPlanDrafts();
  lockAll();
  if (!s) return;
  // Chiude la sessione anche sul server (revoca del refresh token). L'access token scade da solo.
  await fetch("/auth/v1/logout", { method: "POST", headers: { Authorization: `Bearer ${s.accessToken}` } })
    .catch(() => undefined);
}

/** Il core ha rifiutato il token (401): la sessione locale non vale più. */
export function sessionRejected(): void {
  store(null);
}
