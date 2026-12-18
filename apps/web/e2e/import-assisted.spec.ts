import { expect, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir, token } from "./helpers";

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1");
});

test("C2 C3 C4 · caso A assistito: una verifica dopo reimport e doppio tocco", async ({ page, request }) => {
  await fresh(page);
  await expect(page.getByTestId("sim-banner")).toHaveText(/Ambiente di prova · Simulazione/);
  await page.getByLabel("Assistita").check();
  await page.getByLabel("Esempio").selectOption({ label: "Esempio A" });
  await page.getByRole("button", { name: "Apri esempio" }).click();

  // C2: originale accanto a due bozze
  await expect(page.getByRole("img", { name: /Consegna originale, Esempio A/ })).toBeVisible();
  const exam = page.getByTestId("draft-0");
  await expect(exam).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("status-line")).toHaveText("Ho trovato due attività. Controlliamole insieme.");
  await expect(page.getByRole("heading", { name: "Consegna 1 · Verifica" })).toBeFocused();
  await expect(exam.getByLabel("Data", { exact: true })).toHaveValue("2026-12-15");
  await expect(exam.getByLabel("da", { exact: true })).toHaveValue("125");
  await expect(exam.getByLabel("a", { exact: true })).toHaveValue("148");
  await page.screenshot({ path: `${shotsDir}/c2-caso-a-1024x768.png`, fullPage: true });

  // C3: correzione del titolo e conferma della sola verifica, con doppio tocco
  await exam.getByLabel("Titolo").fill("Dinamica da ripassare");
  const confirm = exam.getByRole("button", { name: "Conferma verifica" });
  await confirm.dblclick();
  await expect(exam.getByTestId("status-word")).toHaveText(/Confermata/);

  const hw = page.getByTestId("draft-1");
  await expect(hw).toBeVisible();
  await expect(page.getByRole("heading", { name: "Consegna 2 · Compito" })).toBeFocused();
  await expect(hw.getByRole("radio", { name: "Data da chiarire" })).toBeChecked();
  await expect(hw.getByRole("radio", { name: "Nessuna scadenza" })).not.toBeChecked();
  await expect(hw.locator('[data-issue="MISSING_DUE_DATE"]')).toBeVisible();
  await expect(hw.getByLabel("Esercizi")).toHaveValue("31, 32");
  await hw.getByRole("button", { name: "Lascia da chiarire" }).click();
  await expect(hw.getByTestId("status-word")).toHaveText("Da chiarire");
  await page.screenshot({ path: `${shotsDir}/c3-decisioni-1024x768.png`, fullPage: true });

  // Ricaricamento senza perdita
  await page.reload();
  await expect(page.getByText("Dinamica da ripassare")).toBeVisible();

  await page.getByRole("button", { name: "Termina prova" }).click();
  await expect(page.getByTestId("status-line")).toHaveText("Una verifica confermata. Una consegna da chiarire.");

  // C4: seconda importazione dello stesso esempio (fuori misura) e conteggi
  await page.getByRole("button", { name: "Nuova prova" }).click();
  await page.getByLabel("Assistita").check();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await expect(page.getByText(/era già stato importato/)).toBeVisible();
  await page.reload();
  const h = await token(request);
  const commitments = await (await request.get("/v1/commitments", { headers: h })).json();
  expect(commitments).toHaveLength(1);
  expect(commitments[0].title).toBe("Dinamica da ripassare");
  const drafts = await (await request.get("/v1/drafts", { headers: h })).json();
  expect(drafts).toHaveLength(2);
  expect(drafts.filter((d: { toClarify: boolean }) => d.toClarify)).toHaveLength(1);
  const trials = await (await request.get("/v1/trials", { headers: h })).json();
  expect(trials[0]).toMatchObject({ correctConfirmations: 1, omissions: 0, invented: 0, corrections: 1,
    attempts: 1, costEur: 0, mode: "REPLAY" });
  expect(trials[1]).toMatchObject({ preexistingResult: true, exclusionReason: "RISULTATO_PREESISTENTE" });
});

test("S1-07 · salvataggio automatico con latenza: nessun 412 e titolo completo", async ({ page }) => {
  await fresh(page);
  await page.getByLabel("Assistita").check();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  const exam = page.getByTestId("draft-0");
  await expect(exam).toBeVisible({ timeout: 20_000 });
  const statuses: number[] = [];
  await page.route("**/v1/drafts/*", async (route) => {
    if (route.request().method() === "PATCH") await new Promise((r) => setTimeout(r, 300));
    await route.continue();
  });
  page.on("response", (r) => {
    if (r.request().method() === "PATCH") statuses.push(r.status());
  });
  const title = exam.getByLabel("Titolo");
  await title.fill("");
  await title.pressSequentially("Dinamica da ripassar", { delay: 30 });
  await expect.poll(() => statuses.length, { timeout: 10_000 }).toBeGreaterThan(0);
  await page.waitForTimeout(1500);
  expect(statuses.filter((s) => s === 412)).toHaveLength(0);
  await page.reload();
  await expect(page.getByTestId("draft-0").getByLabel("Titolo")).toHaveValue("Dinamica da ripassar");
});
