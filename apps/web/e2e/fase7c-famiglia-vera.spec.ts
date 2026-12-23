import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { freshRealFamilyAccount, login, setFault, shotsDir } from "./helpers";

// Uscita dalla simulazione: l'adulto invitato (in locale famiglia-vera@passo.test) crea la propria famiglia al primo
// accesso. Nella famiglia vera niente scritta «Simulazione», niente esempi né materiali sintetici, agenda vuota.

test.beforeEach(async ({ request }) => {
  setFault(null);
  await freshRealFamilyAccount(request);
});

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function start(page: Page, actor: string): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page, actor);
}

test("famiglia vera: primo accesso, nessuna simulazione, nessun esempio", async ({ page }) => {
  await start(page, "famiglia-vera");
  await expect(page.getByRole("heading", { level: 1, name: "Crea la tua famiglia" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("sim-banner")).toHaveCount(0);
  await expect(page.getByLabel("Nome della famiglia")).toBeFocused();
  expect(await axe(page)).toEqual([]);

  await page.getByRole("button", { name: "Crea la famiglia" }).click();
  await expect(page.getByRole("alert")).toHaveText("Scrivi il nome della famiglia e come chiamare lo studente.");
  await page.getByLabel("Nome della famiglia").fill("Famiglia Verdi");
  await page.getByLabel("Come chiamiamo lo studente?").fill("Leo");
  await page.screenshot({ path: `${shotsDir}/fase7c-crea-famiglia.png` });
  await page.getByRole("button", { name: "Crea la famiglia" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("who")).toHaveText("Leo · Famiglia Verdi");
  await expect(page.getByTestId("sim-banner")).toHaveCount(0);

  // «Aggiungi»: niente «Demo: esempi»; con il replay (solo frasi sintetiche) si apre l'inserimento manuale.
  await page.getByTestId("nav-add").click();
  const dialog = page.getByRole("dialog", { name: "Aggiungi" });
  await expect(dialog.getByTestId("activity-save")).toBeVisible();
  await expect(dialog.getByTestId("capture-demo")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Chiudi" }).first().click();

  // Materiali: nessun catalogo sintetico; per caricare serve «Documenti veri».
  await page.getByRole("button", { name: "Materiali", exact: true }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Materiali" })).toBeVisible();
  await expect(page.getByText("Materiali di prova (sintetici)")).toHaveCount(0);
  await expect(page.getByTestId("real-upload-off")).toBeVisible();

  // Di nuovo dentro: la famiglia c'è già, si entra direttamente.
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).not.toHaveText("Crea la tua famiglia");
  await expect(page.getByTestId("who")).toHaveText("Leo · Famiglia Verdi");
});

test("famiglia di prova: la scritta «Simulazione» resta", async ({ page }) => {
  await start(page, "profilo-b");
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("sim-banner")).toHaveText(/Ambiente di prova · Simulazione/);
});
