import { execFileSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { type APIRequestContext, expect, type Page } from "@playwright/test";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..", "..");
const SCENARIO = path.join(ROOT, "var", "fault", "replay-scenario.txt");
const STT_SCENARIO = path.join(ROOT, "var", "fault", "stt-scenario.json");

/** CR-004: ciò che passo-stt in REPLAY «sente». null toglie il file: il motore risulta non pronto. */
export function setStt(scenario: object | null): void {
  mkdirSync(path.dirname(STT_SCENARIO), { recursive: true });
  if (scenario === null) rmSync(STT_SCENARIO, { force: true });
  else writeFileSync(STT_SCENARIO, JSON.stringify(scenario));
}

/** Account di prova creati da make seed in Supabase Auth locale. */
export const PASSWORD = process.env.PASSO_DEMO_PASSWORD ?? "passo-locale-2026";
export const email = (actor = "profilo-a") => `${actor}@passo.test`;

/** Azzera prove, bozze, agenda e job della famiglia di prova (make reset-trials), lasciando il seed. */
export function resetHousehold(slug = "fam-1", profiles = false): void {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  execFileSync("uv", ["run", "--quiet", "python", "-m", "passo_db.reset", slug, ...(profiles ? ["--profili"] : [])], {
    cwd: ROOT,
    env: { ...process.env, PASSO_MIGRATION_DATABASE_URL: db },
    stdio: "pipe",
  });
}

/**
 * Uscita dalla simulazione: account famiglia-vera@passo.test in Supabase Auth locale, senza famiglia. Cancella la
 * famiglia vera creata da una prova precedente; le famiglie di prova restano.
 */
export async function freshRealFamilyAccount(request: APIRequestContext): Promise<void> {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  execFileSync("uv", ["run", "--quiet", "python", "-c",
    "from passo_db.real_family import drop_households; drop_households()"], {
    cwd: ROOT,
    env: { ...process.env, PASSO_MIGRATION_DATABASE_URL: db },
    stdio: "pipe",
  });
  const secret = process.env.PASSO_AUTH_JWT_SECRET ?? "dev-only-supabase-jwt-secret-0123456789abcdef";
  const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const unsigned = `${b64({ alg: "HS256", typ: "JWT" })}.${b64({ role: "service_role", iss: "passo-e2e", exp: Math.floor(Date.now() / 1000) + 300 })}`;
  const jwt = `${unsigned}.${createHmac("sha256", secret).update(unsigned).digest("base64url")}`;
  const r = await request.post("/auth/v1/admin/users", {
    headers: { Authorization: `Bearer ${jwt}` },
    data: { id: REAL_FAMILY_ID, email: email("famiglia-vera"), password: PASSWORD, email_confirm: true },
  });
  // 422: l'account c'è già (prova precedente). Va bene: la famiglia è stata cancellata sopra.
  expect([200, 201, 422]).toContain(r.status());
}

export const REAL_FAMILY_ID = "00000000-0000-4000-8000-0000000000d1";

export function setFault(lines: string | null): void {
  mkdirSync(path.dirname(SCENARIO), { recursive: true });
  if (lines === null) rmSync(SCENARIO, { force: true });
  else writeFileSync(SCENARIO, lines);
}

/** Accesso dal modulo di login (Supabase Auth locale). */
export async function login(page: Page, actor = "profilo-a"): Promise<void> {
  await page.getByLabel("Email").fill(email(actor));
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Accedi" }).click();
}

/** Scheda pulita, accesso e vista Importa (Aggiungi) pronta. */
export async function fresh(page: Page, actor = "profilo-a"): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => {
    sessionStorage.clear();
    localStorage.clear();
  });
  await page.goto("/");
  await login(page, actor);
  await openDetailed(page);
}

/** CR-002: l'import guidato da esempi sintetici resta solo nella demo, dentro «Demo: esempi» del pannello. */
export async function openDetailed(page: Page): Promise<void> {
  await page.getByTestId("nav-add").click();
  const dialog = page.getByRole("dialog", { name: "Aggiungi" });
  await dialog.getByText("Demo: esempi").click();
  await dialog.getByRole("button", { name: "Esempi guidati da foto" }).click();
  // Visibile non basta: il pulsante resta disattivato finché il catalogo degli esempi non è arrivato.
  await expect(page.getByRole("button", { name: "Apri esempio" })).toBeEnabled();
}

export async function token(request: APIRequestContext, actor = "profilo-a"): Promise<Record<string, string>> {
  const r = await request.post("/auth/v1/token?grant_type=password", { data: { email: email(actor), password: PASSWORD } });
  return { Authorization: `Bearer ${(await r.json()).access_token}` };
}

/** Aspetta che il core veda il motore di trascrizione così: ricorda per 10 secondi se è pronto. */
export const sttEngine = (request: APIRequestContext, stt: string) =>
  expect.poll(async () => (await (await request.get("/v1/oral/config", { headers: await token(request) })).json()).stt,
    { timeout: 20_000, intervals: [1000] }).toBe(stt);

export const shotsDir = path.join(HERE, "..", "test-results", "screens");

/** Sposta indietro di qualche giorno una prova sintetica: serve a provare regole che contano i giorni (CR-003 I9). */
export function shiftStudy(sessionId: string, days: number): void {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  execFileSync("uv", ["run", "--quiet", "python", "-c", `
import sys, psycopg
sid, days, dsn = sys.argv[1], int(sys.argv[2]), sys.argv[3]
with psycopg.connect(dsn) as c:
    for t, cols, key in (("study_session", ("started_at", "last_event_at", "completed_at"), "id"),
                         ("session_event", ("at",), "session_id"), ("attempt", ("at", "local_date"), "session_id")):
        sets = ", ".join(f"{x} = {x} - make_interval(days => %(d)s)" for x in cols)
        c.execute(f"UPDATE app.{t} SET {sets} WHERE {key} = %(s)s", {"d": days, "s": sid})
    c.execute("UPDATE app.training_decision SET day = day - %s WHERE session_id = %s", (days, sid))
`, sessionId, String(days), db], { cwd: ROOT, stdio: "pipe" });
}
