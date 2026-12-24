import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { login, resetHousehold, setFault, setStt, shotsDir, token } from "./helpers";

// CR-004 O3 · confronto con il materiale. OR07: la parafrasi vale come la frase del libro, i soli nomi no.
// OR08: vincitore e sconfitto invertiti si vedono con le due frasi; una battaglia omessa è solo «non ne hai parlato».
// OR09: «Asio» corretto in «Azio»; un confronto del testo vecchio non compare.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIAL = path.resolve(HERE, "..", "..", "..", "synthetic", "materials", "repubblica-augusto.pdf");
const SHOTS = process.env.PASSO_SHOTS_DIR ?? shotsDir;
const PARAPHRASE = "Nel 43 avanti Cristo Antonio, Lepido e Ottaviano si unirono nel secondo triumvirato.";
const AZIO = "Nel 31 avanti Cristo Ottaviano vinse contro Antonio e Cleopatra ad Azio. Poi Ottaviano diventò il più potente.";

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function upload(request: APIRequestContext): Promise<Record<string, string>> {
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

/** Fino alla risposta confermata, con le pagine 1 e 2 e il testo scritto a mano. */
async function answer(page: Page, text: string): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
  await page.getByRole("button", { name: "Avanti" }).click();
  await page.getByRole("button", { name: "Scegli il materiale" }).click();
  const box = page.getByTestId("oral-material");
  await box.getByRole("checkbox", { name: /Dalla Repubblica ad Augusto/ }).check();
  for (const n of [1, 2, 3, 4]) {
    await box.getByRole("checkbox", { name: `Pagina ${n}`, exact: true }).setChecked(n < 3);
  }
  await box.getByRole("button", { name: "Usa questo materiale" }).click();
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill(text);
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-done")).toBeVisible();
}

async function confirmPoints(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  await expect(page.getByTestId("oral-concept")).toHaveCount(4);
  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toBeVisible();
  await page.getByRole("button", { name: "Torna indietro" }).click();
}

async function compare(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  // Con la O4 arriva prima il riscontro breve: il confronto punto per punto si apre da lì.
  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  await expect(page.getByRole("heading", { name: "Il confronto" })).toBeFocused();
}

const point = (page: Page, id: string) => page.locator(`[data-testid="oral-result"][data-concept="${id}"]`);

async function check(page: Page, name: string): Promise<void> {
  const { width } = page.viewportSize()!;
  expect(await page.evaluate(() => document.documentElement.scrollWidth), `larghezza · ${name}`).toBeLessThanOrEqual(width);
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`), `axe · ${name}`).toEqual([]);
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

test("OR07 · la parafrasi vale come il libro; i soli nomi restano da completare", async ({ page, request }) => {
  await upload(request);
  await answer(page, `${PARAPHRASE} Filippi, Bruto, Cassio.`);
  await confirmPoints(page);
  await compare(page);
  await expect(page.getByTestId("oral-engine")).toHaveText("Il confronto è fatto con regole semplici, può sbagliare.");
  await expect(point(page, "aug-triumvirato")).toContainText("Spiegato");
  await expect(point(page, "aug-filippi")).toContainText("Da completare");
  await expect(point(page, "aug-filippi")).toContainText("non che cosa è successo");
  await expect(page.getByTestId("oral-results")).not.toContainText(/%|voto|punteggio/i);
});

test("OR08 · parti invertite con le due frasi; una battaglia omessa non è un errore", async ({ page, request }) => {
  await upload(request);
  await answer(page, "Nel 31 a.C. ad Azio Antonio sconfisse Ottaviano.");
  await confirmPoints(page);
  await compare(page);
  const azio = point(page, "aug-azio");
  await expect(azio).toContainText("Da controllare");
  await expect(azio).toContainText("Tu hai detto");
  await expect(azio).toContainText("Antonio sconfisse Ottaviano");
  await expect(azio).toContainText("La pagina dice");
  await expect(azio).toContainText("sconfissero quelle di Antonio e Cleopatra");
  await expect(point(page, "aug-filippi")).toContainText("Non ne hai parlato");
  await expect(point(page, "aug-filippi")).not.toContainText("Tu hai detto");
  for (const [w, h, name] of [[810, 1080, "confronto-810x1080"], [1080, 810, "confronto-1080x810"],
    [390, 844, "confronto-390x844"]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await check(page, name);
  }
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.waitForTimeout(400); // i colori cambiano con una transizione
  await check(page, "confronto-390x844-scuro");
  await azio.getByRole("button", { name: /Apri la pagina/ }).click();
  await expect(page.getByTestId("viewer").locator("mark")).toContainText("Azio");
});

test("OR09 · «Asio» corretto in «Azio»; il confronto del testo vecchio non compare", async ({ page, request }) => {
  const h = await upload(request);
  await answer(page, AZIO.replace("Azio", "Asio"));
  await confirmPoints(page);

  // Il testo cambia mentre il confronto è in viaggio: la risposta del testo vecchio va buttata.
  await page.route("**/compare", async (route) => {
    const id = /sessions\/([^/]+)\/compare/.exec(route.request().url())![1]!;
    const view = await (await request.get(`/v1/oral/sessions/${id}`, { headers: h })).json();
    const turn = view.turns[0];
    const r = await request.put(`/v1/oral/turns/${turn.id}/text`, { headers: h,
      data: { revision: turn.revision, segments: [{ id: turn.segments[0].id, text: AZIO, unresolved: false }] } });
    expect(r.status()).toBe(200);
    await request.post(`/v1/oral/turns/${turn.id}/confirm`, { headers: h, data: { revision: turn.revision + 1 } });
    await route.continue();
  }, { times: 1 });
  const answered = page.waitForResponse("**/compare"); // la risposta arriva dopo tre scritture fatte dal test
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  expect((await answered).status()).toBe(412); // la revisione mandata è vecchia
  await expect(page.getByRole("alert")).toContainText("Il testo è cambiato");
  await expect(page.getByTestId("oral-results")).toHaveCount(0);
  await expect(page.getByTestId("oral-turn")).toContainText("ad Azio");

  await compare(page);
  await expect(point(page, "aug-azio")).toContainText("Spiegato");
  await expect(page.getByTestId("oral-results")).not.toContainText("Asio");
});
