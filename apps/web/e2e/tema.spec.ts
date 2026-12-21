import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir } from "./helpers";

// Tema chiaro, scuro o automatico: la scelta in Profilo vale per il dispositivo, «Automatico» segue il sistema,
// e in scuro ogni schermata resta senza violazioni axe (contrasti AA compresi).

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

async function tab(page: Page, name: string): Promise<void> {
  await page.getByRole("button", { name, exact: true }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name })).toBeFocused();
}

test("Tema · Automatico segue il sistema, Scuro resta dopo il ricaricamento, contrasti AA in scuro", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await fresh(page);
  const theme = () => page.evaluate(() => document.documentElement.dataset.theme);
  expect(await theme()).toBe("dark"); // Automatico: il sistema è scuro
  await page.emulateMedia({ colorScheme: "light" });
  await expect.poll(theme).toBe("light");

  await tab(page, "Profilo");
  await page.getByRole("radio", { name: "Scuro" }).check();
  expect(await theme()).toBe("dark");
  await page.reload();
  expect(await theme()).toBe("dark"); // il sistema è chiaro, ma la scelta esplicita vince

  // Pannello «Aggiungi» (CR-001), poi bozze accanto al documento, poi le altre schermate.
  await page.getByTestId("nav-add").click();
  const panel = page.getByRole("dialog", { name: "Aggiungi" });
  await expect(panel).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/tema-scuro-aggiungi.png`, fullPage: true });
  await panel.getByText("Demo: esempi").click();
  await panel.getByRole("button", { name: "Esempi guidati da foto" }).click();
  await page.getByLabel("Assistita").check();
  await expect(page.getByRole("button", { name: "Apri esempio" })).toBeEnabled();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await expect(page.getByTestId("draft-0")).toBeVisible({ timeout: 20_000 });
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/tema-scuro-importa.png`, fullPage: true });
  for (const name of ["Oggi", "Studio", "Agenda", "Materiali", "Profilo"]) {
    await tab(page, name);
    expect(await axe(page), name).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/tema-scuro-${name.toLowerCase()}.png`, fullPage: true });
  }

  await page.getByRole("radio", { name: /Automatico/ }).check();
  expect(await theme()).toBe("light");
});
