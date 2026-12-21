import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Fase 6 · B24a: la dimostrazione completa dell'MVP (proposta v0.2 §7.3) in un solo percorso, solo da tastiera.
// Due pagine sintetiche di fisica collegate alla sessione → piano proposto e accettato → problema 20 N / 5 kg →
// indizio: con le pagine 125–148 assenti nessuna chiamata e Scheda Passo etichettata; con la pagina pertinente
// indizio con link alla pagina → consultazione della fonte → Pausa, chiusura, riapertura, Riprendi sullo stesso
// passaggio e aiuto → Ho finito → riepilogo selettivo senza nota privata.
// Solo il caricamento del file passa dal selettore di sistema (setInputFiles): sull'iPad è il foglio di iOS.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..", "..");
const MATERIALS = path.join(ROOT, "synthetic", "materials");
const DAY = "2026-12-14"; // lunedì: il compito scade martedì 15, si prepara entro il giorno prima
const EX1 = "Forza e massa: trova l'accelerazione";
const SCHEDA = "Scheda sintetica · Dinamica (pp. 125–126)";
const FOTO = "Pagina fotografata sintetica (p. 127)";
const QUOTE = "La forza si misura in newton (N).";

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

/** Chiamate a passo-ai registrate dal core (lab.ai_usage): una per ogni indizio chiesto al modello. */
function aiCalls(): number {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  const out = execFileSync("uv", ["run", "--quiet", "python", "-c",
    "import os, psycopg; c = psycopg.connect(os.environ['DB']); print(c.execute('SELECT count(*) FROM lab.ai_usage').fetchone()[0])"],
  { cwd: ROOT, env: { ...process.env, DB: db }, stdio: ["ignore", "pipe", "ignore"] });
  return Number(out.toString().trim());
}

/** Disponibilità del lunedì e il compito di fisica sulle pagine 125–148 (come l'esempio A, già confermato). */
async function setup(request: APIRequestContext): Promise<void> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  expect((await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: 1, start: "15:00", end: "16:30", kind: "AVAILABLE" }] },
  })).status()).toBe(200);
  const d = await (await request.post("/v1/drafts", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { fields: { kind: "HOMEWORK", subject: "Fisica", title: "Ripasso della dinamica",
      due: { kind: "KNOWN", date: "2026-12-15" }, pages: { from: 125, to: 148 } } },
  })).json();
  expect((await request.post(`/v1/drafts/${d.id}/confirm`, {
    headers: { ...h, "Idempotency-Key": key(), "If-Match": String(d.version) },
  })).status()).toBe(200);
}

async function tab(page: Page, name: string): Promise<void> {
  await page.getByRole("button", { name, exact: true }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name })).toBeFocused();
}

async function chooseOnly(page: Page, labels: string[]): Promise<void> {
  const box = page.getByTestId("session-sources");
  if (!(await box.evaluate((el) => (el as HTMLDetailsElement).open))) await box.locator("summary").press("Enter");
  for (const label of [SCHEDA, FOTO]) {
    const check = box.getByRole("checkbox", { name: new RegExp(label.slice(0, 20)) });
    const want = labels.includes(label);
    if ((await check.isChecked()) !== want) {
      await check.press("Space"); // stato controllato dal server: si aggiorna dopo la risposta
      await expect(check).toBeChecked({ checked: want });
    }
  }
}

async function askHint(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Mi sono bloccato" }).press("Enter");
  await page.getByRole("group", { name: /Che aiuto vuoi/ }).getByRole("button", { name: /Indizio dal tuo materiale/ })
    .press("Enter");
  await expect(page.getByTestId("help").getByRole("heading", { name: /Indizio dal tuo materiale/ })).toBeVisible();
}

test("B24 · dimostrazione completa dell'MVP (§7.3), solo da tastiera", async ({ page, request }) => {
  test.setTimeout(120_000);
  await fresh(page);
  await setup(request);

  // 1 · Due pagine sintetiche di fisica: la scheda con testo (pp. 125–126) e la foto della p. 127 (solo immagine).
  await tab(page, "Materiali");
  for (const file of ["scheda-dinamica.pdf", "pagina-127.png"]) {
    await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(path.join(MATERIALS, file));
  }
  await expect(page.getByTestId("source").filter({ hasText: SCHEDA })).toContainText("pagine stampate 125–126");
  await expect(page.getByTestId("source").filter({ hasText: FOTO })).toBeVisible();

  // 2 · Piano proposto e accettato esplicitamente.
  await tab(page, "Oggi");
  await page.getByLabel("Giorno").fill(DAY);
  await page.getByRole("button", { name: "Modifica", exact: true }).press("Enter"); // Piano UX I3
  await expect(page.getByTestId("candidate")).toHaveCount(1);
  await page.getByLabel("Minuti per Fisica").fill("30");
  await page.getByRole("button", { name: "Proponi il piano" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Proposta di piano" })).toBeFocused();
  await expect(page.getByTestId("active")).toHaveCount(0); // niente è attivo senza conferma
  await page.getByRole("button", { name: "Accetta il piano" }).press("Enter");
  await expect(page.getByTestId("active-blocks").getByTestId("plan-block").first()).toContainText("Fisica");

  // 3 · Dal blocco del piano al problema 20 N / 5 kg.
  await page.getByRole("button", { name: "Inizia Fisica" }).press("Enter");
  await expect(page.getByTestId("step")).toBeVisible(); // Piano UX I4: prima il libro, poi la scelta esplicita
  await page.getByTestId("guided-instead").press("Enter");
  await page.getByRole("button", { name: `Inizia: ${EX1}` }).press("Enter");
  await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeFocused();
  await expect(page.getByTestId("statement")).toContainText("20 N");

  // 4a · Solo la foto della p. 127: niente testo e pagine 125–148 assenti, quindi nessuna chiamata al modello.
  const before = aiCalls();
  await chooseOnly(page, [FOTO]);
  await askHint(page);
  const refusal = page.getByTestId("ai-refusal");
  await expect(refusal).toContainText("non ti propongo un indizio inventato");
  await expect(refusal).toContainText("immagine senza testo");
  await expect(refusal).toContainText("Mancano le pagine 125–126 del libro.");
  await expect(refusal).toContainText("Mancano le pagine 128–148 del libro.");
  await expect(page.getByTestId("curated-fallback")).toContainText("Scheda Passo");
  expect(aiCalls()).toBe(before);
  await page.screenshot({ path: `${shotsDir}/b24-senza-fonte.png`, fullPage: true });

  // 4b · Con la scheda: indizio con citazione e pagina stampata, mai il risultato.
  await chooseOnly(page, [SCHEDA, FOTO]);
  await askHint(page);
  const citation = page.getByTestId("citation").first();
  await expect(citation).toContainText(QUOTE);
  await expect(citation).toContainText("pagina stampata 125");
  await expect(page.locator("main")).not.toContainText("4 m/s");
  expect(aiCalls()).toBe(before + 1);

  // 5 · Consultazione della fonte.
  await citation.getByRole("button", { name: "Apri la pagina" }).press("Enter");
  await expect(page.getByTestId("viewer").locator("mark")).toHaveText(QUOTE);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b24-indizio-con-fonte.png`, fullPage: true });

  // Una nota privata: non deve comparire nel riepilogo per la famiglia.
  await page.getByText("Nota privata (solo per te)").press("Enter");
  await page.getByLabel("Nota privata", { exact: true }).fill("Nota segreta della demo");
  await page.getByRole("button", { name: "Salva la nota" }).press("Enter");

  // 6 · Pausa, chiusura, riapertura, Riprendi sullo stesso passaggio con lo stesso aiuto.
  await page.getByRole("button", { name: "Pausa" }).press("Enter");
  await expect(page.getByRole("button", { name: "Riprendi" })).toBeFocused();
  await expect(page.getByTestId("resume-point")).toContainText("Trova i dati");
  await expect(page.getByTestId("resume-point")).toContainText("Indizio dal tuo materiale");
  await page.reload();
  await expect(page.getByTestId("paused")).toBeVisible();
  await expect(page.getByTestId("resume-point")).toContainText("passaggio 1 di 4 · Trova i dati");
  await page.getByRole("button", { name: "Riprendi" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeFocused();
  await expect(page.getByTestId("help").getByRole("heading", { name: /Indizio dal tuo materiale/ })).toBeVisible();
  await expect(page.getByTestId("citation").first()).toContainText(QUOTE);
  expect(aiCalls()).toBe(before + 1); // lo stesso indizio, senza una nuova chiamata

  // 7 · Ho finito e riepilogo selettivo senza nota privata.
  await page.getByRole("button", { name: "Ho finito l'esercizio" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Riepilogo" })).toBeFocused();
  await expect(page.getByRole("checkbox", { name: /Nota privata/ })).not.toBeChecked();
  await page.getByRole("button", { name: "Mostra l'anteprima" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Anteprima per la famiglia" })).toBeFocused();
  const preview = page.getByTestId("preview");
  await expect(preview).toContainText("Trova i dati");
  await expect(preview).not.toContainText("segreta");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b24-riepilogo.png`, fullPage: true });
});
