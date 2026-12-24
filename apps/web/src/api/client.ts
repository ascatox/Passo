import { accessToken, sessionRejected } from "./auth";
import type { Problem } from "./types";

export class ApiError extends Error {
  constructor(public readonly problem: Problem) {
    super(problem.code);
  }
  get status(): number {
    return this.problem.status;
  }
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  /** Byte da inviare così come sono (audio di «Ripeti con Passo»), con il loro tipo. */
  raw?: Blob;
  idempotencyKey?: string;
  ifMatch?: number;
  signal?: AbortSignal;
  keepalive?: boolean;
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = await accessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  else if (opts.raw) headers["Content-Type"] = opts.raw.type;
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  if (opts.ifMatch !== undefined) headers["If-Match"] = `"${opts.ifMatch}"`;
  const res = await fetch(path, {
    method: opts.method ?? "GET",
    headers,
    body: opts.body === undefined ? opts.raw : JSON.stringify(opts.body),
    signal: opts.signal,
    keepalive: opts.keepalive,
  });
  if (!res.ok) {
    let problem: Problem;
    try {
      problem = (await res.json()) as Problem;
    } catch {
      problem = { status: res.status, code: "INTERNAL", title: res.statusText };
    }
    if (res.status === 401 && token) sessionRejected();
    throw new ApiError({ ...problem, status: res.status });
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
