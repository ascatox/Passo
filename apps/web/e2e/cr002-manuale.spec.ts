import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, shotsDir } from "./helpers";

// CR-002 I3.2 · inserimento manuale reale, senza AI né esempi: dal pannello «Aggiungi» all'agenda, con modifica,
// duplicazione ed eliminazione dall'Agenda. In CI gira anche su WebKit iPad (IMP19).

test.use({ serviceWorkers: "block" });

test.beforeEach(() => {
  resetHousehold("fam-1", true);
});

const panel = (page: Page) => page.getByRole("dialog", { name: "Aggiungi" });

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function start(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => {
    sessionStorage.clear();
    localStorage.clear();
  });
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible();
}

async function openManual(page: Page): Promise<void> {
  await page.getByTestId("nav-add").click();
  await panel(page).getByRole("button", { name: "Inserisci manualmente" }).click();
  await expect(panel(page).getByTestId("activity-form")).toBeVisible();
}

async function fill(page: Page, subject: string, type: string, title: string, when: string): Promise<void> {
  const form = panel(page).getByTestId("activity-form");
  await form.getByLabel("Materia").fill(subject);
  await form.getByText(type, { exact: true }).click();
  await form.getByLabel("Cosa devi fare?").fill(title);
  await form.getByRole("button", { name: when, exact: true }).click();
}

async function agendaItem(page: Page, title: string) {
  return page.getByTestId("agenda-item").filter({ hasText: title });
}

test("IMP01–IMP03: compito, verifica scritta e interrogazione inseriti a mano finiscono in agenda", async ({ page }) => {
  await start(page);
  await openManual(page);
  expect(await axe(page)).toEqual([]);
  // Errori in italiano semplice, focus sul primo campo da completare.
  await panel(page).getByTestId("activity-save").click();
  await expect(panel(page).getByText("Scrivi la materia.")).toBeVisible();
  await expect(panel(page).getByLabel("Materia")).toBeFocused();

  await fill(page, "Matematica", "Compito", "Esercizi 31 e 32", "Domani");
  await panel(page).getByRole("button", { name: "Altri dettagli" }).click();
  await panel(page).getByLabel("Dalla pagina").fill("142");
  await panel(page).getByLabel("Numeri degli esercizi").fill("31, 32");
  await panel(page).getByLabel(/Quanto tempo/).fill("40");
  await page.screenshot({ path: `${shotsDir}/cr002-manuale-compito.png` });
  await panel(page).getByTestId("activity-save").click();
  await expect(panel(page).getByTestId("activity-added")).toContainText("Ho aggiunto «Matematica · Esercizi 31 e 32» alla tua agenda.");
  await expect(panel(page).getByRole("button", { name: "Organizza il pomeriggio" })).toBeVisible();
  await page.screenshot({ path: `${shotsDir}/cr002-manuale-aggiunto.png` });

  await panel(page).getByRole("button", { name: "Aggiungi altro" }).click();
  await fill(page, "Fisica", "Verifica scritta", "Principi della dinamica", "Dopodomani");
  await panel(page).getByTestId("activity-save").click();
  await expect(panel(page).getByTestId("activity-added")).toBeVisible();
  await panel(page).getByRole("button", { name: "Aggiungi altro" }).click();
  await fill(page, "Storia", "Interrogazione", "Augusto", "Data da comunicare");
  await panel(page).getByTestId("activity-save").click();
  await panel(page).getByRole("button", { name: "Apri agenda" }).click();

  await expect(page.getByTestId("agenda-item")).toHaveCount(3);
  await expect(await agendaItem(page, "Esercizi 31 e 32")).toContainText("Compito · Matematica");
  await expect(await agendaItem(page, "Esercizi 31 e 32")).toContainText("circa 40 minuti");
  const exam = await agendaItem(page, "Principi della dinamica");
  await expect(exam).toContainText("Verifica scritta · Fisica");
  await expect(exam.getByTestId("prep")).toBeVisible(); // la verifica porta la sua preparazione
  await expect(await agendaItem(page, "Augusto")).toContainText("Interrogazione · Storia");
  await expect((await agendaItem(page, "Augusto")).getByTestId("due")).toHaveText("data da comunicare");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/cr002-agenda.png`, fullPage: true });

  // IMP18: dopo uscita e nuovo accesso le attività sono ancora lì.
  await page.getByRole("button", { name: "Esci" }).click();
  await login(page);
  await page.getByRole("button", { name: "Agenda", exact: true }).click();
  await expect(page.getByTestId("agenda-item")).toHaveCount(3);
});

test("IMP04, IMP05 e duplica: modifico la data, copio e elimino dopo conferma", async ({ page }) => {
  await start(page);
  await openManual(page);
  await fill(page, "Fisica", "Verifica scritta", "Dinamica", "Domani");
  await panel(page).getByTestId("activity-save").click();
  await panel(page).getByRole("button", { name: "Apri agenda" }).click();

  const item = await agendaItem(page, "Dinamica");
  const before = await item.getByTestId("due").innerText();
  await item.getByRole("button", { name: /^Modifica/ }).click();
  await item.getByRole("button", { name: "Dopodomani" }).click();
  await item.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(item.getByTestId("due")).not.toHaveText(before);
  await expect(page.getByRole("heading", { level: 3, name: /Verifica scritta · Fisica/ })).toBeFocused();

  await item.getByRole("button", { name: /^Duplica/ }).click();
  await item.getByLabel("Cosa devi fare?").fill("Dinamica, recupero");
  await item.getByRole("button", { name: "Aggiungi all'agenda" }).click();
  await expect(page.getByTestId("agenda-item")).toHaveCount(2);

  const copy = await agendaItem(page, "Dinamica, recupero");
  await copy.getByRole("button", { name: /^Elimina/ }).click();
  await expect(copy.getByTestId("confirm-delete")).toContainText("Eliminare «Fisica · Dinamica, recupero»?");
  await page.screenshot({ path: `${shotsDir}/cr002-elimina.png` });
  await copy.getByRole("button", { name: "Annulla" }).click();
  await expect(page.getByTestId("agenda-item")).toHaveCount(2);
  await copy.getByRole("button", { name: /^Elimina/ }).click();
  await copy.getByRole("button", { name: "Elimina", exact: true }).click();
  await expect(page.getByTestId("agenda-item")).toHaveCount(1);
  await page.reload();
  await expect(page.getByTestId("agenda-item")).toHaveCount(1);
});

test("IMP15: chiudo e riapro il pannello a metà inserimento e ritrovo i dati", async ({ page }) => {
  await start(page);
  await openManual(page);
  await panel(page).getByLabel("Materia").fill("Inglese");
  await panel(page).getByText("Studio", { exact: true }).click();
  await panel(page).getByLabel("Cosa devi fare?").fill("Verbi irregolari");
  await panel(page).getByRole("button", { name: "Chiudi" }).click();
  await expect(panel(page)).toBeHidden();
  await page.getByTestId("nav-add").click();
  await expect(panel(page).getByLabel("Materia")).toHaveValue("Inglese");
  await expect(panel(page).getByLabel("Cosa devi fare?")).toHaveValue("Verbi irregolari");
  await expect(panel(page).getByRole("radio", { name: "Studio" })).toBeChecked();
  // «Scrivi liberamente» torna al campo di testo e dimentica i valori.
  await panel(page).getByRole("button", { name: "Scrivi liberamente" }).click();
  await expect(panel(page).getByLabel("Cosa devi fare per scuola?")).toBeFocused();
});

test("Pannello su telefono: nessun contenuto tagliato", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await start(page);
  await openManual(page);
  await panel(page).getByRole("button", { name: "Altri dettagli" }).click();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `${shotsDir}/cr002-manuale-telefono.png`, fullPage: true });
});

test("IMP14 e IMP20: senza interpretazione del testo il pannello apre l'inserimento manuale, senza esempi", async ({ page }) => {
  await page.route("**/v1/features", (r) => r.fulfill({ json: { demo: false, capture: "OFF" } }));
  await start(page);
  await page.getByTestId("nav-add").click();
  await expect(panel(page).getByTestId("capture-off")).toBeVisible();
  await expect(panel(page).getByTestId("activity-form")).toBeVisible();
  await expect(panel(page).getByText("Demo: esempi")).toHaveCount(0);
  await expect(panel(page).getByLabel("Materia")).toBeFocused();
  await fill(page, "Inglese", "Studio", "Verbi irregolari", "Senza scadenza");
  await panel(page).getByTestId("activity-save").click();
  await expect(panel(page).getByTestId("activity-added")).toBeVisible();
  await page.screenshot({ path: `${shotsDir}/cr002-senza-ai.png` });
});

test("Fornitore reale: il pannello dice che il testo va a un servizio esterno; «Togli» toglie una riga", async ({ page }) => {
  await page.route("**/v1/features", (r) => r.fulfill({ json: { demo: true, capture: "LIVE" } }));
  await start(page);
  await page.evaluate(() => sessionStorage.setItem("passo.captureClock", "2026-12-14T14:30:00+01:00"));
  await page.getByTestId("nav-add").click();
  await expect(panel(page).getByTestId("capture-external")).toContainText("servizio AI esterno");
  await panel(page).getByLabel("Cosa devi fare per scuola?").fill(
    "Domani ho matematica esercizi 315, 321 e 326 pagina 801, mercoledì verifica di fisica sulla dinamica e " +
    "venerdì interrogazione di storia su Augusto.");
  await panel(page).getByRole("button", { name: "Organizza i compiti" }).click();
  await expect(panel(page).getByRole("button", { name: "Conferma e aggiungi 3 attività" })).toBeVisible();
  await panel(page).getByRole("button", { name: /^Togli Storia/ }).click();
  await expect(panel(page).getByTestId("capture-row")).toHaveCount(2);
  await panel(page).getByRole("button", { name: "Conferma e aggiungi 2 attività" }).click();
  await expect(panel(page).getByTestId("capture-outcome")).toContainText("Ho aggiunto 2 attività alla tua agenda.");
  await expect(panel(page).getByRole("button", { name: "Organizza il pomeriggio" })).toBeVisible();
  await page.screenshot({ path: `${shotsDir}/cr002-testo-aggiunto.png` });
});

test("I3.5: la stessa attività inserita due volte chiede prima di raddoppiare", async ({ page }) => {
  // Il focus va subito su «Aggiungi comunque»: senza transizioni axe non misura un colore a metà (WebKit).
  await page.emulateMedia({ reducedMotion: "reduce" });
  await start(page);
  await openManual(page);
  await fill(page, "Matematica", "Compito", "Esercizi 31 e 32", "Domani");
  await panel(page).getByTestId("activity-save").click();
  await expect(panel(page).getByTestId("activity-added")).toBeVisible();
  await panel(page).getByRole("button", { name: "Aggiungi altro" }).click();
  await fill(page, "matematica", "Compito", "esercizi 31 e 32", "Domani");
  await panel(page).getByTestId("activity-save").click();
  const dup = panel(page).getByTestId("activity-duplicate");
  await expect(dup).toContainText("C'è già un'attività uguale in agenda");
  await expect(dup.getByRole("button", { name: "Aggiungi comunque" })).toBeFocused();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/cr002-doppione.png` });
  await dup.getByRole("button", { name: "Aggiungi comunque" }).click();
  await expect(panel(page).getByTestId("activity-added")).toBeVisible();
});
