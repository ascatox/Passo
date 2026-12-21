import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { login, openDetailed, resetHousehold, setFault, shotsDir } from "./helpers";

// CR-001 · aggiungere i compiti in linguaggio naturale. Interpretazione in replay (frasi sintetiche); istante di
// riferimento fisso come negli esempi della CR: lunedì 14 dicembre 2026, 14:30, Europe/Rome.
const REF = "2026-12-14T14:30:00+01:00";
const CASO_A = "Domani ho matematica esercizi 315, 321 e 326 pagina 801, mercoledì verifica di fisica sulla dinamica " +
  "e venerdì interrogazione di storia su Augusto.";
const CASO_B = "Fisica. Martedì 15 dicembre verifica sui tre principi della dinamica. Ripassare le pagine 125–148. " +
  "Per gli esercizi 31 e 32 vi comunicherò la scadenza.";

async function start(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => {
    sessionStorage.clear();
    localStorage.clear();
  });
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible();
  await page.evaluate((ref) => sessionStorage.setItem("passo.captureClock", ref), REF);
}

const panel = (page: Page) => page.getByRole("dialog", { name: "Aggiungi" });

async function write(page: Page, text: string): Promise<void> {
  await panel(page).getByRole("textbox").fill(text);
  await panel(page).getByRole("button", { name: /^(Invia|Organizza i compiti)$/ }).click();
}

async function rowsText(page: Page): Promise<string[]> {
  return (await panel(page).getByTestId("capture-row").allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());
}

async function axe(page: Page): Promise<string[]> {
  const r = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

test.beforeEach(() => {
  resetHousehold("fam-1");
  setFault(null);
});

test.afterAll(() => setFault(null));

test("AT01: tre compiti in un messaggio, da Oggi, con una sola conferma", async ({ page }) => {
  await start(page);
  await page.getByTestId("today-add").click();
  await expect(panel(page)).toBeVisible();
  await expect(panel(page).getByLabel("Cosa devi fare per scuola?")).toBeFocused();
  // Nessuna scelta iniziale di modalità.
  await expect(panel(page).getByText(/Manuale|Assistita/)).toHaveCount(0);
  await page.screenshot({ path: `${shotsDir}/cr001-pannello-vuoto.png` });
  await write(page, CASO_A);
  await expect(panel(page).getByTestId("capture-headline")).toHaveText("Ho trovato tre attività. Le aggiungo all'agenda?");
  expect(await rowsText(page)).toEqual([
    "Mar 15 dic Matematica Esercizi 315, 321 e 326 · pag. 801 Correggi Togli",
    "Mer 16 dic Fisica Verifica sulla dinamica Correggi Togli",
    "Ven 18 dic Storia Interrogazione su Augusto Correggi Togli",
  ]);
  // Zero campi da compilare dopo il messaggio: solo le caselle delle righe e il campo per continuare.
  await expect(panel(page).locator("input:not([type=checkbox]), select")).toHaveCount(0);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/cr001-caso-a-riepilogo.png` });
  await panel(page).getByRole("button", { name: "Conferma e aggiungi 3 attività" }).click();
  await expect(panel(page).getByTestId("capture-outcome")).toContainText("3 attività aggiunte");
  await expect(panel(page).getByRole("button", { name: "Organizza il pomeriggio" })).toBeVisible();
  await panel(page).getByRole("button", { name: "Apri agenda" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Agenda" })).toBeVisible();
  await expect(page.getByTestId("capture-last")).toContainText("Ultimo inserimento: 3 attività aggiunte");
  for (const t of ["Esercizi 315, 321 e 326", "Verifica sulla dinamica", "Interrogazione su Augusto"]) {
    await expect(page.getByText(t).first()).toBeVisible();
  }
});

test("AT02 e AT13: una scadenza mancante resta da chiarire, poi si completa senza doppioni", async ({ page }) => {
  await start(page);
  await page.getByTestId("nav-add").click();
  await write(page, CASO_B);
  await expect(panel(page).getByRole("heading", { name: "Da chiarire" })).toBeVisible();
  await expect(panel(page).getByTestId("capture-question")).toHaveCount(0); // nessuna domanda bloccante
  await expect(panel(page).getByTestId("capture-deferred-note")).toHaveText("Gli esercizi resteranno in Da chiarire.");
  expect(await rowsText(page)).toEqual([
    "Mar 15 dic Fisica Verifica sui tre principi della dinamica · pp. 125–148 Correggi Togli",
    "Data da comunicare Fisica Esercizi 31 e 32 Correggi Togli La data deve ancora essere comunicata",
  ]);
  await page.screenshot({ path: `${shotsDir}/cr001-caso-b.png` });
  await panel(page).getByRole("button", { name: "Aggiungi la verifica" }).click();
  await expect(panel(page).getByTestId("capture-outcome")).toContainText("1 attività aggiunta · 1 da chiarire");
  await panel(page).getByRole("button", { name: "Aggiungi altro" }).click();

  await write(page, "Gli esercizi 31 e 32 sono per venerdì");
  await expect(panel(page).getByText("Completa un'attività che era in Da chiarire.")).toBeVisible();
  expect(await rowsText(page)).toEqual(["Ven 18 dic Fisica Esercizi 31 e 32 Correggi Togli Completa un'attività che era in Da chiarire."]);
  await panel(page).getByRole("button", { name: "Aggiungi gli esercizi" }).click();
  await expect(panel(page).getByTestId("capture-outcome")).toContainText("1 attività aggiunta");
  await panel(page).getByRole("button", { name: "Apri agenda" }).click();
  await expect(page.getByText("Niente in sospeso.")).toBeVisible();
  await expect(page.getByTestId("agenda-item").filter({ hasText: "Esercizi 31 e 32" })).toHaveCount(1);
});

test("AT03: «Anzi, storia è giovedì» cambia solo quella riga", async ({ page }) => {
  await start(page);
  await page.getByTestId("today-add").click();
  await write(page, CASO_A);
  await expect(panel(page).getByTestId("capture-row")).toHaveCount(3);
  await expect(panel(page).getByLabel("Continua a scrivere o correggi")).toBeVisible();
  await write(page, "Anzi, storia è giovedì");
  await expect(panel(page).getByText("Ho corretto: Storia · Interrogazione su Augusto · gio 17 dic.")).toBeVisible();
  expect(await rowsText(page)).toEqual([
    "Mar 15 dic Matematica Esercizi 315, 321 e 326 · pag. 801 Correggi Togli",
    "Mer 16 dic Fisica Verifica sulla dinamica Correggi Togli",
    "Gio 17 dic Storia Interrogazione su Augusto Correggi Togli",
  ]);
  // Si può anche escludere una riga: il conteggio del pulsante si aggiorna.
  await panel(page).getByRole("checkbox", { name: /Matematica/ }).uncheck();
  await expect(panel(page).getByRole("button", { name: "Conferma e aggiungi 2 attività" })).toBeVisible();
});

test("AT05 e AT15: spostamento con prima/dopo, deselezionato finché non lo si sceglie", async ({ page }) => {
  await start(page);
  await page.getByTestId("today-add").click();
  await write(page, "Martedì verifica di chimica sull'atomo");
  await panel(page).getByRole("button", { name: "Aggiungi la verifica" }).click();
  await panel(page).getByRole("button", { name: "Aggiungi altro" }).click();
  await write(page, "Mercoledì verifica di inglese e la prof ha spostato la verifica di chimica a giovedì");
  await expect(panel(page).getByRole("heading", { name: "Modifiche all'agenda" })).toBeVisible();
  await expect(panel(page).getByText("dal 15 al 17 dicembre")).toBeVisible();
  const move = panel(page).getByRole("checkbox", { name: /Chimica/ });
  await expect(move).not.toBeChecked();
  await expect(panel(page).getByRole("button", { name: "Aggiungi la verifica" })).toBeVisible();
  await move.check();
  await page.screenshot({ path: `${shotsDir}/cr001-spostamento.png` });
  await panel(page).getByRole("button", { name: "Aggiungi 1 e sposta 1" }).click();
  await expect(panel(page).getByTestId("capture-outcome")).toContainText("1 attività aggiunta · 1 impegno spostato");
});

test("AT08: timeout e frase non gestita: testo conservato, Riprova, appunto", async ({ page }) => {
  await start(page);
  setFault("capture * TIMEOUT\n");
  await page.getByTestId("today-add").click();
  await write(page, CASO_A);
  await expect(panel(page).getByTestId("capture-failed")).toContainText("Il testo non è perso");
  await expect(panel(page).getByRole("textbox")).toHaveValue(CASO_A);
  setFault(null);
  await panel(page).getByRole("button", { name: "Riprova" }).click();
  await expect(panel(page).getByTestId("capture-row")).toHaveCount(3);
  await panel(page).getByRole("button", { name: "Annulla" }).click();

  await write(page, "porta il libro di musica");
  await expect(panel(page).getByTestId("capture-failed")).toContainText("capisco solo le frasi di esempio");
  await panel(page).getByRole("button", { name: "Salva come appunto" }).click();
  await expect(panel(page).getByText("Salvato come appunto.").first()).toBeVisible();
  await panel(page).getByRole("button", { name: "Chiudi" }).click();
  await page.getByRole("button", { name: "Agenda" }).click();
  await expect(page.getByTestId("capture-note")).toContainText("porta il libro di musica");
  await expect(page.getByText("Niente in sospeso.")).toBeVisible(); // un appunto non entra nel piano
});

test("AT11: da Studio il pannello si apre e si chiude senza perdere il passaggio; tastiera", async ({ page }) => {
  await start(page);
  await page.getByRole("button", { name: "Studio" }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Studio" })).toBeFocused();
  await page.getByRole("button", { name: /^Inizia: / }).first().press("Enter");
  const step = page.getByRole("heading", { name: "Trova i dati" });
  await expect(step).toBeFocused();
  await page.getByTestId("nav-add").focus();
  await page.keyboard.press("Enter");
  await expect(panel(page).getByLabel("Cosa devi fare per scuola?")).toBeFocused();
  await page.keyboard.type("scrivo qualcosa");
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(page.getByTestId("nav-add")).toBeFocused(); // focus restituito
  await expect(step).toBeVisible(); // stesso passaggio, nessun timer o piano avviato
  // Il testo non è perso alla chiusura.
  await page.keyboard.press("Enter");
  await expect(panel(page).getByRole("textbox")).toHaveValue("scrivo qualcosa");
  await page.keyboard.press("Escape");
});

test("Schermate: iPad in verticale e testo al 200%", async ({ page }) => {
  await page.setViewportSize({ width: 810, height: 1080 });
  await start(page);
  await page.getByTestId("today-add").click();
  await write(page, CASO_B);
  await expect(panel(page).getByTestId("capture-row")).toHaveCount(2);
  await page.screenshot({ path: `${shotsDir}/cr001-ipad-verticale.png`, fullPage: true });
  expect(await axe(page)).toEqual([]);
  // 200%: il pannello non scorre in orizzontale.
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  const overflow = await panel(page).evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `${shotsDir}/cr001-ipad-200.png`, fullPage: true });
});

test("Demo: l'import guidato da esempi resta raggiungibile dal pannello", async ({ page }) => {
  await start(page);
  await openDetailed(page);
  await expect(page.getByLabel("Assistita")).toBeVisible();
  await page.screenshot({ path: `${shotsDir}/cr001-prima-importa.png` });
  // Vecchi link a Importa: aprono il pannello.
  await page.goto("/#importa");
  await expect(panel(page)).toBeVisible();
});
