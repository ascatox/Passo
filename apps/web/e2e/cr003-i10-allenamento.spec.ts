import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shiftStudy, shotsDir, token } from "./helpers";

// CR-003 I10 · allenamento 3-8-4 dentro Oggi. AL10: il piano accettato non cambia. AL11: pausa e ripresa sullo stesso
// esercizio con l'aiuto aperto. AL12: si finisce senza rete e il giorno dopo la scelta si spiega. Senza fornitori AI.

test.use({ timezoneId: "Europe/Rome" });

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${crypto.randomUUID()}`;
/** Oggi in Italia, come lo intende il server. */
const iso = (days = 0) => new Date(Date.now() + days * 86_400_000).toLocaleDateString("sv-SE", { timeZone: "Europe/Rome" });
/** Soluzioni degli esercizi brevi usati qui: il server non le manda mai. */
const ANSWERS: [RegExp, string][] = [[/slitta di 3 kg/, "6 m/s²"], [/scatola di 5 kg/, "7 m/s²"],
  [/carrello di 9 kg/, "5 m/s²"], [/pallone medicinale/, "8 m/s²"]];

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

interface Ctx { pid: string; h: Record<string, string>; plan: () => Promise<unknown> }

/** Obiettivo scelto e piano di oggi accettato: un blocco di Fisica da 25 minuti, consegna fra `due` giorni. */
async function setup(request: APIRequestContext, { goal = true, due = 5 } = {}): Promise<Ctx> {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, { headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: null, onDate: iso(), start: "15:00", end: "15:35", kind: "AVAILABLE" }] } });
  if (goal) {
    await request.put(`/v1/profiles/${pid}/learning/goal`, { headers: h, data: { skillId: "fis-ricavare-accelerazione" } });
  }
  const d = await (await request.post("/v1/drafts", { headers: { ...h, "Idempotency-Key": key() },
    data: { fields: { kind: "HOMEWORK", subject: "Fisica", title: "Problemi di fisica", due: { kind: "KNOWN", date: iso(due) } } } })).json();
  const c = await (await request.post(`/v1/drafts/${d.id}/confirm`, {
    headers: { ...h, "Idempotency-Key": key(), "If-Match": String(d.version) } })).json();
  const base = `/v1/profiles/${pid}/plans/${iso()}`;
  const p = await (await request.post(`${base}/proposals`, { headers: { ...h, "Idempotency-Key": key() },
    data: { items: [{ commitmentId: c.commitment.id, minutes: 25, splittable: false }], order: "AUTO" } })).json();
  expect((await request.post(`/v1/plans/${p.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } })).status()).toBe(200);
  return { pid, h, plan: async () => (await (await request.get(base, { headers: h })).json()).active };
}

async function open(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await expect(page.getByTestId("active")).toBeVisible();
}

async function answer(page: Page): Promise<void> {
  const text = await page.getByTestId("statement").innerText();
  await page.getByTestId("attempt").getByRole("textbox").fill(ANSWERS.find(([r]) => r.test(text))![1]);
  await page.getByRole("button", { name: "Controlla" }).click();
}

/** Mezzo minuto di lavoro: un segnale, con il tempo di salvarlo sul dispositivo. */
async function beat(page: Page): Promise<void> {
  await page.clock.runFor(30_000);
  await page.waitForTimeout(60);
}

const training = (page: Page) => page.getByTestId("training");

test("AL10 · 15 minuti in un blocco da 25: rifiutare e allenarsi lasciano il piano intatto", async ({ page, request }) => {
  const { plan } = await setup(request);
  const before = await plan();
  await open(page);
  await expect(training(page).getByRole("heading")).toHaveText("Fisica · Ricavare l'accelerazione · circa 15 minuti");
  await expect(page.getByTestId("training-reason")).toHaveText(
    "Hai scelto questo obiettivo e ho ancora poche prove tue. Partiamo da un esempio svolto.");
  await expect(page.getByRole("button", { name: "Inizia Fisica" })).toBeVisible(); // il compito resta la prima azione
  await page.getByRole("button", { name: "Perché questo esercizio?" }).click();
  await expect(page.getByTestId("training-why")).toContainText(
    "Usa 15 minuti del blocco «Fisica» delle 15:00. Ne restano 10 per il compito. Il piano non cambia.");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i10-oggi.png`, fullPage: true });

  await page.getByRole("button", { name: "Più tardi" }).click();
  await expect(training(page)).toHaveAttribute("data-status", "POSTPONED");
  await expect(page.locator("#training-later")).toBeFocused();
  expect(await plan()).toEqual(before);
  await page.reload();
  await expect(training(page)).toHaveAttribute("data-status", "POSTPONED"); // non torna da sola

  await page.getByRole("button", { name: "Fallo ora (15 minuti)" }).click();
  await expect(page.getByRole("heading", { name: "Ti mostro" })).toBeVisible();
  await expect(page.getByTestId("phase")).toContainText("a = 27 N / 3 kg = 9 m/s²");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i10-ti-mostro.png`, fullPage: true });
  await page.getByRole("button", { name: "Facciamolo insieme" }).click();
  await expect(page.getByRole("heading", { name: "Facciamolo insieme" })).toBeFocused();
  await answer(page);
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  await expect(page.getByText("Come ci sei arrivato?")).toHaveCount(0);
  await page.screenshot({ path: `${shotsDir}/i10-insieme.png`, fullPage: true });
  await page.getByRole("button", { name: "Adesso prova tu" }).click();
  await expect(page.getByRole("heading", { name: "Adesso prova tu" })).toBeFocused();
  await expect(page.getByTestId("help-text")).toHaveCount(0);
  await answer(page);
  await page.getByRole("button", { name: "Da solo" }).click();
  await page.getByRole("button", { name: "Ho finito", exact: true }).click();

  await expect(page.getByTestId("training-end")).toContainText("Hai risolto l'esercizio finale senza suggerimenti.");
  await expect(page.getByTestId("training-next")).toContainText("Una prova in un altro giorno, domani.");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i10-fine.png`, fullPage: true });
  await page.getByRole("button", { name: "Torna a Oggi" }).click();
  await expect(training(page)).toHaveAttribute("data-status", "DONE");
  await expect(page.getByRole("button", { name: "Inizia Fisica" })).toBeVisible(); // il compito è ancora da fare
  await expect(page.getByTestId("progress")).toContainText("0 di 1");
  expect(await plan()).toEqual(before);
});

test("chi vuole solo fare i compiti: niente pannello senza obiettivo, e nessuno spazio tolto a un compito per domani", async ({ page, request }) => {
  await setup(request, { goal: false });
  await open(page);
  await expect(training(page)).toHaveCount(0);
  resetHousehold("fam-1", true);
  await setup(request, { due: 1 });
  await open(page);
  await expect(training(page)).toHaveAttribute("data-status", "NO_TIME");
  await expect(training(page).getByRole("button")).toHaveCount(0);
});

test("AL11 · pausa e ripresa sullo stesso esercizio con l'aiuto aperto; timer nascosto", async ({ page, request }) => {
  await setup(request);
  await open(page);
  await page.getByRole("button", { name: "Inizia l'allenamento" }).click();
  await page.getByRole("button", { name: "Facciamolo insieme" }).click();
  await expect(page.getByTestId("training-time")).toHaveCount(0); // timer nascosto
  await page.getByRole("button", { name: "Mi serve un aiuto" }).click();
  expect(await axe(page)).toEqual([]);
  await page.getByRole("group", { name: "Che aiuto vuoi?" }).getByRole("button", { name: "Indizio", exact: true }).click();
  await expect(page.getByTestId("help-text")).toHaveText("Quale grandezza vuoi isolare?");
  await expect(page.getByTestId("formulary")).toBeVisible();
  const statement = await page.getByTestId("statement").innerText();
  await page.getByRole("button", { name: "Pausa" }).click();
  await expect(page.getByTestId("resume-point")).toContainText("fase 2 di 3 · Facciamolo insieme, con l'aiuto «Indizio» aperto");
  await expect(page.getByRole("button", { name: "Chiudi per oggi" })).toBeVisible();

  await page.reload();
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.getByTestId("other-session")).toContainText("Ricavare l'accelerazione"); // Riprendi viene prima
  await expect(training(page)).toHaveCount(0);
  await page.screenshot({ path: `${shotsDir}/i10-riprendi.png`, fullPage: true });
  await page.getByRole("button", { name: "Riprendi" }).click();
  await page.locator("#resume").click();
  await expect(page.getByTestId("statement")).toHaveText(statement);
  await expect(page.getByTestId("help-text")).toHaveText("Quale grandezza vuoi isolare?");
});

test("alla fine dei 15 minuti si sceglie: continuare, salvare o chiudere; senza risposta non c'è un esito", async ({ page, context, request }) => {
  await setup(request);
  await page.clock.install();
  await open(page);
  await page.getByRole("button", { name: "Inizia l'allenamento" }).click();
  await expect(page.getByRole("heading", { name: "Ti mostro" })).toBeVisible();
  // L'orologio del dispositivo avanza a segnali regolari, senza rete: il server non accetta orari nel futuro.
  await context.setOffline(true);
  for (let i = 0; i < 28; i++) await beat(page);
  await expect(page.getByTestId("time-up")).toHaveCount(0);
  await page.getByRole("button", { name: "Mostra il tempo" }).click();
  await expect(page.getByTestId("training-time")).toHaveText("14 di 15 minuti");
  for (let i = 0; i < 3; i++) await beat(page);
  await expect(page.getByTestId("time-up")).toBeVisible();
  await page.screenshot({ path: `${shotsDir}/i10-tempo.png`, fullPage: true });
  await page.getByRole("button", { name: "Continuo ancora un po'" }).click();
  await expect(page.getByTestId("time-up")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Ti mostro" })).toBeVisible(); // niente si interrompe da solo
  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await expect(page.getByTestId("training-end")).toContainText("Hai iniziato, ed è già un passo.");
  await expect(page.getByTestId("attempt")).toHaveCount(0);
});

test("AL12 · si finisce senza rete, si corregge al ritorno, e il giorno dopo la scelta si spiega", async ({ page, context, request }) => {
  const { pid, h } = await setup(request);
  await open(page);
  await page.getByRole("button", { name: "Inizia l'allenamento" }).click();
  await expect(page.getByRole("heading", { name: "Ti mostro" })).toBeVisible();
  await context.setOffline(true);
  await page.getByRole("button", { name: "Facciamolo insieme" }).click();
  await page.getByRole("button", { name: "Mi serve un aiuto" }).click();
  await page.getByRole("group", { name: "Che aiuto vuoi?" }).getByRole("button", { name: "Formula", exact: true }).click();
  await expect(page.getByTestId("help-text")).toContainText("a = F / m");
  await page.getByRole("button", { name: "Adesso prova tu" }).click();
  await expect(page.getByRole("heading", { name: "Adesso prova tu" })).toBeFocused();
  await answer(page);
  await expect(page.getByTestId("attempt-outcome")).toHaveText("Salvata qui. La controllo quando torna la rete.");
  await page.getByRole("button", { name: "Da solo" }).click();
  await page.getByRole("button", { name: "Ho finito", exact: true }).click();
  await expect(page.getByTestId("training-end")).toContainText("Hai dato una risposta anche all'esercizio finale.");
  await expect(page.getByTestId("training-next")).toContainText("Lo scelgo quando torna la rete.");
  await page.screenshot({ path: `${shotsDir}/i10-senza-rete.png`, fullPage: true });
  await context.setOffline(false);
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  await expect(page.getByTestId("training-next")).toContainText("domani");

  // Il giorno dopo.
  const s = await (await request.get(`/v1/profiles/${pid}/training/${iso()}`, { headers: h })).json();
  shiftStudy(s.sessionId, 1);
  await page.reload();
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(training(page)).toHaveAttribute("data-status", "PROPOSED");
  await expect(page.getByTestId("training-reason")).toContainText("L'ultima volta ci sei riuscito senza suggerimenti.");
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Cosa sto imparando" }).click();
  await page.getByTestId("card-fis-ricavare-accelerazione").getByText("Le mie prove").click();
  await expect(page.getByTestId("trainings")).toContainText("fatto");
  await expect(page.getByTestId("trainings")).toContainText("Perché: Hai scelto questo obiettivo");
  await page.screenshot({ path: `${shotsDir}/i10-giorno-dopo.png`, fullPage: true });
});

test("schermi piccoli e tema scuro: niente scorrimento orizzontale, contrasti a posto", async ({ page, request }) => {
  await setup(request);
  await page.emulateMedia({ colorScheme: "dark" });
  await open(page);
  const fits = async () => {
    for (const size of [{ width: 810, height: 1080 }, { width: 1080, height: 810 }, { width: 390, height: 844 }]) {
      await page.setViewportSize(size);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    }
    expect(await axe(page)).toEqual([]);
  };
  await expect(training(page)).toBeVisible();
  await fits();
  await page.screenshot({ path: `${shotsDir}/i10-telefono-scuro.png`, fullPage: true });
  await page.getByRole("button", { name: "Inizia l'allenamento" }).click();
  await page.getByRole("button", { name: "Facciamolo insieme" }).click();
  await expect(page.getByTestId("attempt")).toBeVisible();
  await fits();
  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await expect(page.getByTestId("training-end")).toBeVisible();
  await fits();
});
