/** Passi comuni alle prove di «Ripeti con Passo» (CR-004 O5-O6). */
import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { login, shotsDir, token } from "./helpers";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIAL = path.resolve(HERE, "..", "..", "..", "synthetic", "materials", "repubblica-augusto.pdf");
const SHOTS = process.env.PASSO_SHOTS_DIR ?? shotsDir;

export const C1 = "Nel 43 avanti Cristo Antonio, Lepido e Ottaviano si unirono nel secondo triumvirato.";
export const AZIO = "Nel 31 avanti Cristo Ottaviano vinse contro Antonio e Cleopatra ad Azio. Poi Ottaviano diventò il più potente.";
export const FILIPPI = "Nel 42 a.C. Antonio e Ottaviano sconfissero Bruto e Cassio.";

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

export async function upload(request: APIRequestContext): Promise<Record<string, string>> {
  const h = await token(request);
  const data = readFileSync(MATERIAL);
  const ticket = await (await request.post("/v1/sources/uploads", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { mime: "application/pdf", size: data.length, sha256: createHash("sha256").update(data).digest("hex") },
  })).json();
  expect((await request.put(ticket.uploadUrl, { data })).status()).toBe(204);
  expect((await request.post(`/v1/sources/${ticket.source.id}/complete`, { headers: h })).ok()).toBe(true);
  return h;
}

export async function openOral(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
  await page.getByRole("button", { name: "Avanti" }).click();
}

/** Materiale sintetico «Dalla Repubblica ad Augusto», con le pagine indicate. */
export async function pick(page: Page, pages: number[] = [1, 2]): Promise<void> {
  await page.getByRole("button", { name: "Scegli il materiale" }).click();
  const box = page.getByTestId("oral-material");
  await box.getByRole("checkbox", { name: /Dalla Repubblica ad Augusto/ }).check();
  for (const n of [1, 2, 3, 4]) {
    await box.getByRole("checkbox", { name: `Pagina ${n}`, exact: true }).setChecked(pages.includes(n));
  }
  await box.getByRole("button", { name: "Usa questo materiale" }).click();
}

export async function confirmPoints(page: Page, points = 4): Promise<void> {
  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  await expect(page.getByTestId("oral-concept")).toHaveCount(points);
  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toBeVisible();
  await page.getByRole("button", { name: "Torna indietro" }).click();
}

export async function write(page: Page, button: string, text: string): Promise<void> {
  await page.getByRole("button", { name: button }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill(text);
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await page.getByRole("button", { name: "Conferma testo" }).click();
}

/** Giorno 1 fino al riscontro, con il testo scritto a mano. */
export async function listened(page: Page, text: string): Promise<void> {
  await openOral(page);
  await pick(page);
  await write(page, "Scrivo il testo a mano", text);
  await expect(page.getByTestId("oral-done")).toBeVisible();
  await confirmPoints(page);
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  await expect(page.getByRole("heading", { name: "Com'è andata" })).toBeFocused();
}

export async function check(page: Page, name: string): Promise<void> {
  const { width } = page.viewportSize()!;
  expect(await page.evaluate(() => document.documentElement.scrollWidth), `larghezza · ${name}`).toBeLessThanOrEqual(width);
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`), `axe · ${name}`).toEqual([]);
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

export async function shots(page: Page, name: string): Promise<void> {
  for (const [w, h] of [[810, 1080], [1080, 810], [390, 844]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await page.getByTestId("oral").scrollIntoViewIfNeeded();
    await check(page, `${name}-${w}x${h}`);
  }
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.waitForTimeout(400); // i colori cambiano con una transizione
  await check(page, `${name}-390x844-scuro`);
  await page.emulateMedia({ colorScheme: "light" });
  await page.setViewportSize({ width: 1080, height: 810 });
}

/** CR-004 O8: sposta indietro le date dei dati sintetici della memoria orale, per provare il «giorno dopo». */
export function shiftOral(days: number): void {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  execFileSync("uv", ["run", "--quiet", "python", "-c", `
import sys, psycopg
days, dsn = int(sys.argv[1]), sys.argv[2]
with psycopg.connect(dsn) as c:
    c.execute("UPDATE app.oral_result SET day = day - %(d)s, created_at = created_at - make_interval(days => %(d)s)",
              {"d": days})
`, String(days), db], { cwd: path.resolve(HERE, "..", "..", ".."), stdio: "pipe" });
}

/**
 * Giorno 1 della CR: due punti spiegati, poi la domanda su Filippi con un indizio. Si chiude conservando gli esiti.
 * Si torna alla schermata iniziale di «Ripeti con Passo».
 */
export async function dayOne(page: Page): Promise<void> {
  await listened(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Prova una domanda" }).click();
  const question = page.getByTestId("oral-question");
  await expect(question.getByRole("heading")).toContainText("Filippi");
  await question.getByRole("button", { name: "Mi serve un indizio" }).click();
  await question.getByRole("radio", { name: "Sì, l'ho usato" }).check();
  await write(page, "Scrivo la risposta", FILIPPI);
  const close = page.getByRole("button", { name: "Chiudi per oggi" });
  const next = question.getByRole("button", { name: "Basta così" });
  await expect(close.or(next)).toBeVisible();
  if (await next.isVisible()) await next.click();
  await close.click();
  await page.getByRole("button", { name: "Salva e chiudi" }).click();
  await reopen(page);
}

export async function reopen(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
}
