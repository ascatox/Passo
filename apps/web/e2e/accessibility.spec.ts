import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir } from "./helpers";

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1");
});

for (const vp of [{ width: 1024, height: 768 }, { width: 768, height: 1024 }]) {
  test(`axe e layout a ${vp.width}x${vp.height}`, async ({ page }) => {
    await page.setViewportSize(vp);
    await fresh(page);
    // tastiera: si apre l'esempio senza puntatore
    await page.getByLabel("Assistita").focus();
    await page.keyboard.press("Space");
    await page.getByRole("button", { name: "Apri esempio" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("draft-0")).toBeVisible({ timeout: 20_000 });
    await page.screenshot({ path: `${shotsDir}/revisione-${vp.width}x${vp.height}.png`, fullPage: true });
    // cast: @axe-core/playwright è tipizzato su una versione più recente di Playwright
    const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    const summary = results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
    expect(summary).toEqual([]);
    if (vp.width < 960) {
      // In verticale l'originale è richiudibile sopra la bozza e si riapre senza perdere il punto
      await page.getByText(/Nascondi la consegna originale/).click();
      await page.getByTestId("draft-0").getByLabel("Titolo").fill("Punto conservato");
      await page.getByText(/Torna alla consegna originale/).click();
      await expect(page.getByTestId("draft-0").getByLabel("Titolo")).toHaveValue("Punto conservato");
    }
  });
}

test("zoom del testo al 200%: nessun contenuto tagliato in orizzontale", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await fresh(page);
  await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await expect(page.getByTestId("draft-0")).toBeVisible({ timeout: 20_000 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `${shotsDir}/testo-200-1024x768.png`, fullPage: true });
});
