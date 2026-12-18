import { expect, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, token } from "./helpers";

test.beforeEach(() => resetHousehold("fam-1"));
test.afterEach(() => setFault(null));

test("C5 · con TIMEOUT continuo il modulo manuale resta operativo", async ({ page }) => {
  setFault("* * TIMEOUT\n");
  await fresh(page);
  await page.getByLabel("Assistita").check();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await expect(page.getByTestId("status-line")).toHaveText("Sto leggendo la consegna.");
  await expect(page.getByRole("button", { name: "Continua a mano" })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByTestId("status-line")).toHaveText(
    "Puoi continuare a mano. Le modifiche salvate restano disponibili.");
  await page.getByRole("button", { name: "Continua a mano" }).click();
  const d = page.getByTestId("draft-0");
  await d.getByLabel("Tipo").selectOption("EXAM");
  // Si ricarica dopo il salvataggio: una modifica ancora in coda mentre un'altra è in volo non è garantita.
  const saved = page.waitForResponse((r) => r.request().method() === "PATCH" && /\/v1\/drafts\//.test(r.url())
    && (r.request().postData() ?? "").includes("Fisica"));
  await d.getByLabel("Materia").fill("Fisica");
  await saved;
  await page.reload();
  await expect(page.getByTestId("draft-0").getByLabel("Materia")).toHaveValue("Fisica");
});

test("S1-03 · «Passa al manuale» durante l'attesa: nessuna bozza AI tardiva", async ({ page, request }) => {
  setFault("* 1 TIMEOUT\n"); // il secondo tentativo riuscirebbe
  await fresh(page);
  await page.getByLabel("Assistita").check();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await page.getByRole("button", { name: "Passa al manuale" }).click();
  const d = page.getByTestId("draft-0");
  await d.getByLabel("Tipo").selectOption("EXAM");
  await d.getByLabel("Materia").fill("Fisica");
  await d.getByLabel("Titolo").fill("Tre principi della dinamica");
  await d.getByRole("radio", { name: "Data nota" }).check();
  await d.getByLabel("Data", { exact: true }).fill("2026-12-15");
  await d.getByRole("button", { name: "Conferma verifica" }).click();
  await expect(d.getByTestId("status-word")).toHaveText(/Confermata/);
  await page.waitForTimeout(6000); // oltre il ritardo del secondo tentativo
  const h = await token(request);
  const drafts = await (await request.get("/v1/drafts", { headers: h })).json();
  expect(drafts.filter((x: { origin: string }) => x.origin === "AI")).toHaveLength(0);
  expect(await (await request.get("/v1/commitments", { headers: h })).json()).toHaveLength(1);
});

test("Demo passo 4 · caso B a mano: verifica 17/12 e esercizi da chiarire", async ({ page, request }) => {
  await fresh(page);
  await page.getByLabel("Manuale").check();
  await page.getByLabel("Esempio").selectOption({ label: "Esempio B" });
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await page.getByRole("button", { name: "Mostra testo del documento" }).click();
  const d0 = page.getByTestId("draft-0");
  await d0.getByLabel("Tipo").selectOption("EXAM");
  await d0.getByLabel("Materia").fill("Fisica");
  await d0.getByLabel("Titolo").fill("Moto rettilineo uniforme");
  await d0.getByRole("radio", { name: "Data nota" }).check();
  await d0.getByLabel("Data", { exact: true }).fill("2026-12-17");
  await d0.getByLabel("da", { exact: true }).fill("81");
  await d0.getByLabel("a", { exact: true }).fill("104");
  await d0.getByRole("button", { name: "Conferma verifica" }).click();
  await expect(d0.getByTestId("status-word")).toHaveText(/Confermata/);
  await page.getByRole("button", { name: "Aggiungi una consegna" }).click();
  const d1 = page.getByTestId("draft-1");
  await d1.getByLabel("Tipo").selectOption("HOMEWORK");
  await d1.getByLabel("Materia").fill("Fisica");
  await d1.getByLabel("Titolo").fill("Esercizi 17 e 18");
  await d1.getByLabel("Esercizi").fill("17, 18");
  await d1.getByRole("radio", { name: "Data da chiarire" }).check();
  await d1.getByRole("button", { name: "Lascia da chiarire" }).click();
  await page.getByRole("button", { name: "Termina prova" }).click();
  await expect(page.getByTestId("status-line")).toHaveText("Una verifica confermata. Una consegna da chiarire.");
  const trials = await (await request.get("/v1/trials", { headers: await token(request) })).json();
  expect(trials[0]).toMatchObject({ method: "MANUAL", mode: "MANUAL", correctConfirmations: 1, omissions: 0,
    invented: 0, transcriptOpened: true, attempts: 0 });
  expect(trials[0].durationActiveMs).toBeGreaterThan(0);
});
