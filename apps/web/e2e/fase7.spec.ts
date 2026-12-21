import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { fresh, login, resetHousehold, setFault, shotsDir } from "./helpers";

// Fase 7a: schermata di risveglio dello staging (B25), PIN del dispositivo condiviso (§3.12), formulario generato
// in bozza con approvazione (B20, T06). Solo materiali sintetici, modello in replay.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIALS = path.resolve(HERE, "..", "..", "..", "synthetic", "materials");
const SCHEDA = "Scheda sintetica · Dinamica (pp. 125–126)";
const EX1 = "Forza e massa: trova l'accelerazione";

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function go(page: Page, tab: string, heading: string): Promise<void> {
  await page.getByRole("button", { name: tab, exact: true }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
}

async function startWithScheda(page: Page): Promise<void> {
  await go(page, "Materiali", "Materiali");
  await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(path.join(MATERIALS, "scheda-dinamica.pdf"));
  await expect(page.getByTestId("source").filter({ hasText: SCHEDA })).toContainText("pagine stampate 125–126");
  await go(page, "Studio", "Studio");
  await page.getByRole("button", { name: `Inizia: ${EX1}` }).press("Enter");
  await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeFocused();
  await page.getByTestId("session-sources").locator("summary").click();
  const box = page.getByRole("checkbox", { name: new RegExp(SCHEDA.slice(0, 20)) });
  await box.click();
  await expect(box).toBeChecked();
}

test.describe("B25", () => {
  // Il service worker dello studio offline (B14) può fare lui le richieste: in WebKit quelle non passano da
  // page.route e il finto «servizio addormentato» non si vedrebbe. Qui serve solo la rete simulata.
  test.use({ serviceWorkers: "block" });

  test("B25 · servizio che si risveglia: messaggio chiaro, poi l'app si apre da sola", async ({ page }) => {
    // Il core «dorme» (502 da nginx) finché /readyz non ha risposto 200 almeno una volta.
    let awake = false;
    let probes = 0;
    await page.route("**/v1/me", (route) => (awake ? route.fallback() : route.fulfill({ status: 502, body: "" })));
    await page.route("**/readyz", (route) => {
      if (probes++ < 1) return route.fulfill({ status: 503, body: "{}" });
      awake = true;
      return route.fallback();
    });
    await page.goto("/");
    await page.evaluate(() => sessionStorage.clear());
    await page.goto("/");
    await login(page);
    await expect(page.getByRole("heading", { level: 1, name: "Passo si sta svegliando" })).toBeVisible();
    expect(await axe(page)).toEqual([]);
    // Sveglio: si apre la prima vista, Oggi.
    await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible({ timeout: 20_000 });
  });
});

test("PIN · note private chiuse dopo il ricaricamento, PIN sbagliato, giusto, poi dimenticato", async ({ page }) => {
  await fresh(page);
  await go(page, "Profilo", "Profilo");
  await page.getByLabel("PIN (da 4 a 6 cifre)").fill("2468");
  await page.getByLabel("Ripeti il PIN").fill("2468");
  await page.getByRole("button", { name: "Imposta il PIN" }).press("Enter");
  await expect(page.getByText("PIN salvato.")).toBeVisible();
  expect(await axe(page)).toEqual([]);

  await go(page, "Studio", "Studio");
  await page.getByRole("button", { name: `Inizia: ${EX1}` }).press("Enter");
  await page.locator("details.notes").filter({ hasText: "Nota privata" }).locator("summary").click();
  await page.getByLabel("Nota privata", { exact: true }).fill("Oggi ero stanco");
  await page.getByRole("button", { name: "Salva la nota" }).press("Enter");
  await expect(page.getByText("Nota salvata.")).toBeAttached();
  await expect.poll(async () => (await page.request.get("/readyz")).status()).toBe(200);

  // Ricaricare chiude le note: il PIN resta solo in memoria.
  await page.reload();
  await expect(page.getByTestId("pin-gate").first()).toContainText("protette dal PIN");
  await expect(page.locator("main")).not.toContainText("Oggi ero stanco");
  const gate = page.getByTestId("pin-gate").first();
  await gate.getByLabel("PIN").fill("1111");
  await gate.getByRole("button", { name: "Apri" }).press("Enter");
  await expect(gate.getByRole("alert")).toContainText("Ancora 4 tentativi");
  expect(await axe(page)).toEqual([]);
  await gate.getByLabel("PIN").fill("2468");
  await gate.getByRole("button", { name: "Apri" }).press("Enter");
  await page.locator("details.notes").filter({ hasText: "Nota privata" }).locator("summary").click();
  await expect(page.getByLabel("Nota privata", { exact: true })).toHaveValue("Oggi ero stanco");
  await page.screenshot({ path: `${shotsDir}/fase7-pin.png`, fullPage: true });

  // PIN dimenticato: si toglie solo cancellando note private e domande.
  await go(page, "Profilo", "Profilo");
  await page.getByRole("button", { name: "Ho dimenticato il PIN" }).press("Enter");
  await page.getByRole("button", { name: "Cancella le note e togli il PIN" }).press("Enter");
  await expect(page.getByText("PIN tolto e 1 nota cancellata.")).toBeVisible();
  await go(page, "Studio", "Studio");
  await page.getByRole("button", { name: "Riprendi" }).press("Enter");
  await expect(page.getByTestId("pin-gate")).toHaveCount(0);
  await page.locator("details.notes").filter({ hasText: "Nota privata" }).locator("summary").click();
  await expect(page.getByLabel("Nota privata", { exact: true })).toHaveValue("");
});

test("B20 · formulario in bozza dalla scheda: pagina apribile, approva, correggi, scarta", async ({ page }) => {
  await fresh(page);
  await startWithScheda(page);
  const panel = page.getByTestId("formulary");
  await panel.locator("summary").click();
  await panel.getByRole("button", { name: "Prepara il formulario" }).press("Enter");
  const entries = panel.getByTestId("formula-entry");
  await expect(entries).toHaveCount(3);
  await expect(entries.first()).toContainText("F = m × a");
  await expect(entries.first()).toContainText("Da controllare");
  await expect(entries.first()).toContainText("pagina stampata 126");
  await expect(page.locator("main")).not.toContainText("4 m/s");

  await entries.first().getByRole("button", { name: "Approva" }).press("Enter");
  await expect(entries.first()).toContainText("Approvata");
  await entries.nth(1).getByRole("button", { name: "Correggi" }).press("Enter");
  await entries.nth(1).getByLabel("Nome").fill("Accelerazione");
  await entries.nth(1).getByRole("button", { name: "Salva la correzione" }).press("Enter");
  await expect(entries.nth(1)).toContainText("corretta da te");
  await entries.nth(2).getByRole("button", { name: "Scarta" }).press("Enter");
  await expect(entries.nth(2)).toContainText("Scartata");

  await entries.first().getByRole("button", { name: "Apri la pagina" }).press("Enter");
  await expect(page.getByTestId("viewer").locator("mark")).toContainText("F = m × a");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/fase7-formulario.png`, fullPage: true });
});
