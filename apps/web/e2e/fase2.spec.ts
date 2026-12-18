import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, test } from "@playwright/test";
import { email, fresh, login, resetHousehold, setFault, shotsDir, token } from "./helpers";

const CASE_A = "case_7f3a";
const CASE_A2 = "case_9d4e"; // Esempio A bis: stessa verifica, mercoledì 16 dicembre

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
  resetHousehold("fam-2", true);
});

async function axe(page: import("@playwright/test").Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

/** Importa un esempio dall'API (worker reale in replay) e conferma la verifica. */
async function confirmExam(request: APIRequestContext, h: Record<string, string>, caseId: string): Promise<void> {
  const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;
  const imp = await (await request.post("/v1/imports", { headers: { ...h, "Idempotency-Key": key() }, data: { caseId } })).json();
  let view = imp;
  await expect.poll(async () => {
    view = await (await request.get(`/v1/imports/${imp.id}`, { headers: h })).json();
    return view.status;
  }, { timeout: 20_000 }).toBe("READY");
  const exam = view.drafts.find((d: { fields: { kind: string } }) => d.fields.kind === "EXAM");
  const r = await request.post(`/v1/drafts/${exam.id}/confirm`, {
    headers: { ...h, "Idempotency-Key": key(), "If-Match": String(exam.version) },
  });
  expect(r.status()).toBe(200);
}

test("B08 · accesso Supabase, errore di password, uscita e famiglie isolate", async ({ page, request }) => {
  await page.goto("/");
  await page.evaluate(() => sessionStorage.clear());
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Accedi a Passo" })).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.getByLabel("Email").fill(email("profilo-a"));
  await page.getByLabel("Password").fill("sbagliata-0000");
  await page.getByRole("button", { name: "Accedi" }).click();
  await expect(page.getByRole("alert")).toHaveText("Email o password non corrette.");

  await page.getByLabel("Password").fill("");
  await login(page, "profilo-a");
  await expect(page.getByTestId("who")).toHaveText("Profilo A · Famiglia di prova 1");
  await confirmExam(request, await token(request, "profilo-a"), CASE_A);
  await page.getByRole("button", { name: "Agenda" }).click();
  await expect(page.getByTestId("agenda-item")).toHaveCount(1);

  await page.getByRole("button", { name: "Esci" }).click();
  await expect(page.getByRole("heading", { name: "Accedi a Passo" })).toBeVisible();
  await login(page, "profilo-b");
  await expect(page.getByTestId("who")).toHaveText("Profilo B · Famiglia di prova 2");
  await page.getByRole("button", { name: "Agenda" }).click();
  await expect(page.getByText("Nessun impegno confermato.", { exact: false })).toBeVisible();
  await expect(page.getByTestId("agenda-item")).toHaveCount(0);
  await page.screenshot({ path: `${shotsDir}/b08-famiglia-2-agenda-vuota.png`, fullPage: true });
});

test("B10 · T09 due foto della stessa verifica: conflitto e rettifica esplicita", async ({ page, request }) => {
  const h = await token(request);
  await confirmExam(request, h, CASE_A);
  await confirmExam(request, h, CASE_A2);
  await fresh(page);
  await page.getByRole("button", { name: "Agenda" }).click();
  await expect(page.getByRole("heading", { name: "Agenda", exact: true })).toBeFocused();

  const items = page.getByTestId("agenda-item");
  await expect(items).toHaveCount(2); // mai fuse da sole
  await expect(items.nth(0).getByTestId("due")).toHaveText("martedì 15 dicembre 2026");
  await expect(items.nth(0).getByTestId("prep")).toContainText("Preparazione entro lunedì 14 dicembre 2026");
  const similar = page.getByTestId("similar");
  await expect(similar).toHaveCount(1);
  await expect(similar).toContainText("mercoledì 16 dicembre 2026 (da Esempio A bis)");
  await page.screenshot({ path: `${shotsDir}/t09-simili-1024x768.png`, fullPage: true });
  expect(await axe(page)).toEqual([]);

  await similar.getByRole("button", { name: "Sì, è la stessa" }).click();
  await expect(items).toHaveCount(1);
  const conflict = page.getByTestId("conflict");
  await expect(conflict).toContainText("Vale martedì 15 dicembre 2026, già confermata, finché non scegli.");
  await expect(items.first().getByTestId("due")).toHaveText("martedì 15 dicembre 2026");
  await page.screenshot({ path: `${shotsDir}/t09-conflitto-1024x768.png`, fullPage: true });
  expect(await axe(page)).toEqual([]);

  await page.reload(); // la data confermata resta valida anche dopo un ricaricamento
  await expect(page.getByTestId("conflict")).toBeVisible();
  await page.getByRole("button", { name: "Usa mercoledì 16 dicembre 2026" }).click();
  await expect(page.getByTestId("conflict")).toHaveCount(0);
  await expect(items.first().getByTestId("due")).toHaveText("mercoledì 16 dicembre 2026");
  await expect(items.first().getByTestId("prep")).toContainText("martedì 15 dicembre 2026");

  // Preparazione modificabile, mai dopo la verifica
  await items.first().getByRole("button", { name: /Cambia/ }).click();
  await page.getByLabel("Preparazione entro").fill("2026-12-12");
  await page.getByRole("button", { name: "Salva" }).click();
  await expect(items.first().getByTestId("prep")).toContainText("sabato 12 dicembre 2026");
  await expect(items.first().getByTestId("prep")).toContainText("scelta da te");
  await page.screenshot({ path: `${shotsDir}/t09-rettifica-1024x768.png`, fullPage: true });
});

test("B10 · bozza da chiarire risolta dall'agenda", async ({ page, request }) => {
  await confirmExam(request, await token(request), CASE_A); // lascia aperti gli esercizi con data da chiarire
  await fresh(page);
  await page.getByRole("button", { name: "Agenda" }).click();
  await page.getByRole("button", { name: /Consegna 1.*Compito/ }).click();
  const d = page.getByTestId("draft-0");
  await d.getByRole("radio", { name: "Data nota" }).check();
  await d.getByLabel("Data", { exact: true }).fill("2026-12-18");
  await d.getByRole("button", { name: "Conferma" }).click();
  await expect(page.getByText("Niente in sospeso.")).toBeVisible();
  await expect(page.getByTestId("agenda-item")).toHaveCount(2);
});

test("B09 · profilo, dimensione del testo e disponibilità", async ({ page }) => {
  await fresh(page);
  await page.getByRole("button", { name: "Profilo" }).click();
  await expect(page.getByTestId("no-slots")).toBeVisible(); // nessuna disponibilità presunta
  await page.getByLabel("Durata di un blocco (minuti)").fill("20");
  await page.getByRole("radio", { name: "Grande", exact: true }).check();
  await page.getByLabel("Mostra il timer durante lo studio").uncheck();
  await page.getByRole("button", { name: "Salva preferenze" }).click();
  await expect(page.getByText("Preferenze salvate.")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-text-size", "LARGE");

  await page.getByRole("button", { name: "Aggiungi fascia" }).click();
  await page.getByRole("button", { name: "Aggiungi fascia" }).click();
  const second = page.getByTestId("slot-1");
  await second.getByLabel("Dalle").fill("16:00"); // sovrapposta alla prima (15–17)
  await page.getByRole("button", { name: "Salva disponibilità" }).click();
  await expect(second.getByText("Si sovrappone a un'altra fascia dello stesso giorno.")).toBeVisible();
  await second.getByLabel("Quando").selectOption({ label: "ogni mercoledì" });
  await page.getByRole("button", { name: "Salva disponibilità" }).click();
  await expect(page.getByText("Disponibilità salvata.")).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b09-profilo-1024x768.png`, fullPage: true });

  await page.reload();
  await expect(page.getByLabel("Durata di un blocco (minuti)")).toHaveValue("20");
  await expect(page.getByTestId("slot-1").getByLabel("Quando")).toHaveValue("3");
  await expect(page.locator("html")).toHaveAttribute("data-text-size", "LARGE");
});

test("B18 · ritagli dal bbox accanto ai campi", async ({ page }) => {
  await fresh(page);
  await page.getByLabel("Assistita").check();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  const exam = page.getByTestId("draft-0");
  await expect(exam).toBeVisible({ timeout: 20_000 });
  const crops = exam.getByTestId("evidence-crop");
  await expect(crops).toHaveCount(5); // tipo, materia, titolo, scadenza, pagine
  await expect(exam.getByRole("img", { name: "Ritaglio dal documento, pagina 1 del file: «Martedì 15 dicembre 2026»" }))
    .toBeVisible();
  const box = await crops.nth(3).locator(".crop").boundingBox();
  expect(box!.width).toBeGreaterThan(150);
  expect(box!.height).toBeLessThan(60); // un ritaglio, non la pagina intera
  await exam.screenshot({ path: `${shotsDir}/b18-ritagli.png` });
  expect(await axe(page)).toEqual([]);
});
