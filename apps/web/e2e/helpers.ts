import { execFileSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { type APIRequestContext, expect, type Page } from "@playwright/test";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..", "..");
const SCENARIO = path.join(ROOT, "var", "fault", "replay-scenario.txt");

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

export const shotsDir = path.join(HERE, "..", "test-results", "screens");
