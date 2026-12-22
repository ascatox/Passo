import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { PASSWORD, login, resetHousehold, setFault } from "./helpers";

// Fase 7b (decisione D6): interruttore «Documenti veri» acceso da un adulto con la password, foto vera caricata e
// ridotta nel browser, scadenza mostrata, spegnimento che cancella, «Elimina tutti i miei dati». La «foto» è una
// schermata della pagina stessa: nessun dato vero.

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

async function start(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible({ timeout: 20_000 });
}

test("D6 · documenti veri: spenti di default, accesi dall'adulto, foto caricata, spenti e cancellati", async ({ page }) => {
  await start(page);
  const photo = { name: "diario.jpg", mimeType: "image/jpeg", buffer: await page.screenshot({ type: "jpeg", quality: 60 }) };

  // Spenti: una foto vera è rifiutata con un messaggio che dice cosa fare.
  await go(page, "Materiali", "Materiali");
  await expect(page.getByTestId("documents-state")).toContainText("Documenti veri spenti");
  await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(photo);
  await expect(page.getByRole("alert")).toContainText("serve il consenso di un adulto");

  // Profilo: nota informativa, due consensi, password dell'adulto.
  await go(page, "Profilo", "Profilo");
  const docs = page.getByTestId("documents");
  await docs.getByText(/Nota informativa per l'adulto/).click();
  await expect(docs).toContainText("Zero Data Retention");
  const on = docs.getByRole("button", { name: "Accendi i documenti veri" });
  await expect(on).toBeDisabled();
  await docs.getByLabel(/partano verso il modello/).check();
  await docs.getByLabel(/restino su Passo/).check();
  await docs.getByLabel("Password dell'adulto").fill("password-sbagliata");
  await on.click();
  await expect(docs.getByRole("status")).toHaveText("La password non è corretta.");
  await docs.getByLabel("Password dell'adulto").fill(PASSWORD);
  await on.click();
  await expect(docs.getByRole("status")).toContainText("Documenti veri accesi");
  await expect(docs).toContainText("si cancella da solo dopo 30 giorni");
  expect(await axe(page)).toEqual([]);

  // Materiali: la foto ora entra, ridotta, con la data di cancellazione.
  await go(page, "Materiali", "Materiali");
  await expect(page.getByTestId("documents-state")).toContainText("Documenti veri accesi");
  await page.getByLabel(/Foto, PNG o PDF/).setInputFiles(photo);
  const card = page.getByTestId("source").filter({ hasText: "diario" });
  await expect(card).toContainText(/documento vero, si cancella da solo il \d+ \w+/);
  expect(await axe(page)).toEqual([]);

  // Spegnere cancella subito.
  await go(page, "Profilo", "Profilo");
  await docs.getByRole("button", { name: "Spegni i documenti veri" }).click();
  await docs.getByRole("button", { name: "Spegni e cancella" }).click();
  await expect(docs.getByRole("status")).toHaveText("Documenti veri spenti. 1 documento cancellato.");
  await go(page, "Materiali", "Materiali");
  await expect(page.getByTestId("source").filter({ hasText: "diario" })).toHaveCount(0);
});

test("D6 · «Elimina tutti i miei dati» chiede la parola e la password", async ({ page }) => {
  await start(page);
  await go(page, "Profilo", "Profilo");
  const docs = page.getByTestId("documents");
  await docs.getByRole("button", { name: "Elimina tutti i miei dati" }).click();
  const erase = docs.getByRole("button", { name: "Elimina definitivamente" });
  await docs.getByLabel("Password dell'adulto per eliminare").fill(PASSWORD);
  await docs.getByLabel("Scrivi ELIMINA per confermare").fill("elimin");
  await expect(erase).toBeDisabled();
  await docs.getByLabel("Scrivi ELIMINA per confermare").fill("elimina"); // la tastiera dell'iPad può non mettere le maiuscole
  await expect(erase).toBeEnabled();
  expect(await axe(page)).toEqual([]);
  await erase.click();
  await expect(docs.getByRole("status")).toContainText("Dati eliminati");
});
