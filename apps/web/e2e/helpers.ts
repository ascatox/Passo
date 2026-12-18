import { execFileSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { APIRequestContext, Page } from "@playwright/test";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..", "..");
const SCENARIO = path.join(ROOT, "var", "fault", "replay-scenario.txt");

/** Azzera prove, bozze, impegni e job della famiglia di prova (make reset-trials), lasciando il seed. */
export function resetHousehold(slug = "fam-1"): void {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  execFileSync("uv", ["run", "--quiet", "python", "-m", "passo_db.reset", slug], {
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

export async function fresh(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => {
    sessionStorage.clear();
    localStorage.clear();
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Apri esempio" }).waitFor();
}

export async function token(request: APIRequestContext, actor = "profilo-a"): Promise<Record<string, string>> {
  const r = await request.post("/dev/login", { data: { actor } });
  return { Authorization: `Bearer ${(await r.json()).token}` };
}

export const shotsDir = path.join(HERE, "..", "test-results", "screens");
