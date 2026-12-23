import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// CR-003 I8 · tentativo a fine esercizio: AL04 autonomia dichiarata, AL05 una volta sola anche senza rete, AL06 unità.

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const EX = "Forza e massa: trova l'accelerazione";
const CARD = "card-fis-ricavare-accelerazione";

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function studio(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Studio" })).toBeVisible();
}

async function finish(page: Page, hint = false): Promise<void> {
  await page.getByRole("button", { name: `Inizia: ${EX}` }).click();
  await expect(page.locator("#step-title")).toBeFocused();
  if (hint) {
    await page.getByRole("button", { name: "Mi sono bloccato" }).click();
    await page.getByRole("group", { name: /Che aiuto vuoi/ }).getByRole("button", { name: "Indizio", exact: true }).click();
    await expect(page.getByTestId("help-text")).toBeVisible();
  }
  await page.getByRole("button", { name: "Ho finito l'esercizio" }).click();
  await expect(page.locator("#summary-title")).toBeFocused();
}

async function answer(page: Page, text: string): Promise<void> {
  await page.getByTestId("attempt").getByRole("textbox").fill(text);
  await page.getByRole("button", { name: "Controlla" }).click();
}

async function history(request: APIRequestContext) {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  return (await request.get(`/v1/profiles/${pid}/learning/skills/fis-ricavare-accelerazione`, { headers: h })).json();
}

test("AL06 · unità mancante e grandezza sbagliata chiedono una correzione; «4,0 N/kg» è giusta e resta com'è scritta", async ({ page, request }) => {
  await studio(page);
  await finish(page);
  const card = page.getByTestId("attempt");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i8-risposta.png`, fullPage: true });

  await answer(page, "4");
  await expect(card.getByRole("alert")).toHaveText("Manca l'unità di misura. Aggiungila dopo il numero.");
  await answer(page, "4 kg");
  await expect(card.getByRole("alert")).toHaveText("Questa unità misura un'altra grandezza. Rileggi che cosa chiede l'esercizio.");
  await page.screenshot({ path: `${shotsDir}/i8-unita.png`, fullPage: true });
  await answer(page, "4,0 N/kg");
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  await expect(page.getByTestId("attempt-answer")).toHaveText("4,0 N/kg");
  await expect(page.locator("#attempt-title")).toHaveText("La tua risposta"); // correggere non aggiunge tentativi

  await page.getByRole("button", { name: "Salta" }).click();
  await expect(page.getByTestId("attempt-how")).toContainText("Come ci sei arrivato: non indicato.");
  await expect.poll(async () => (await history(request)).counts).toMatchObject({ assessed: 1, correct: 1, autonomyUnknown: 1 });
});

test("AL04 · un indizio aperto non decide nulla; dico io come ci sono arrivato e posso cambiarlo", async ({ page, request }) => {
  await studio(page);
  await finish(page, true);
  await answer(page, "100 m/s²");
  await expect(page.getByTestId("attempt-outcome")).toHaveText("Non torna ancora. Puoi riprovare o fermarti qui.");
  await expect(page.getByTestId("attempt")).not.toContainText("4 m/s");
  expect((await history(request)).attempts[0].attempt.autonomy).toBe("UNKNOWN");

  await page.getByRole("button", { name: "Non lo so" }).click(); // I9: l'errore ipotizzato si può lasciar perdere
  await page.getByRole("button", { name: "Con un suggerimento" }).click();
  await page.getByTestId("attempt").getByRole("button", { name: "Indizio" }).click();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i8-come.png`, fullPage: true });
  await page.getByTestId("attempt").getByRole("button", { name: "Salva", exact: true }).click();
  await expect(page.getByTestId("attempt-how")).toContainText("con un suggerimento (indizio)");

  await page.getByRole("button", { name: "Riprova" }).click();
  await answer(page, "4 m/s²");
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  await expect(page.locator("#attempt-title")).toHaveText("La tua risposta · tentativo 2");
  await page.getByRole("button", { name: "Con il formulario" }).click();
  await expect(page.getByTestId("attempt-how")).toContainText("con il formulario");

  await page.getByRole("button", { name: "Cosa sto imparando" }).click();
  await expect(page.getByTestId(CARD)).toContainText("Già provato");
  await page.getByTestId(CARD).getByText("Le mie prove").click();
  await expect(page.getByTestId("skill-counts")).toContainText("Giuste: 0 su 1."); // conta il primo tentativo
  await expect(page.getByTestId(CARD).locator("li")).toHaveCount(2);
  await expect(page.getByTestId("learning")).not.toContainText("%");
  for (const [width, height] of [[810, 1080], [1080, 810], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    expect(await axe(page)).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/i8-storico-${width}x${height}.png`, fullPage: true });
  }
});

test("AL05 · doppio tocco su Controlla: un solo tentativo", async ({ page, request }) => {
  await studio(page);
  await finish(page);
  await page.getByTestId("attempt").getByRole("textbox").fill("4 m/s²");
  await page.getByRole("button", { name: "Controlla" }).dblclick();
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  expect((await history(request)).attempts).toHaveLength(1);
});

test("AL05 · rispondo senza rete, chiudo, riapro e torna la rete: un tentativo, corretto una volta", async ({ page, context, request, browserName }) => {
  test.skip(browserName !== "chromium", "Prova offline automatica solo su Chromium");
  await studio(page);
  const sw = await page.evaluate(async () => {
    if (!("serviceWorker" in navigator) || !(await navigator.serviceWorker.getRegistration())) return false;
    await navigator.serviceWorker.ready;
    return true;
  });
  test.skip(!sw, "Service worker assente: server di sviluppo. Usa PASSO_E2E_BASE_URL su una build.");
  await page.reload();
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: `Inizia: ${EX}` }).click();
  await expect(page.locator("#step-title")).toBeFocused();

  await context.setOffline(true);
  await page.getByRole("button", { name: "Pausa" }).click();
  await page.reload();
  await page.getByRole("button", { name: "Riprendi" }).click();
  await page.getByRole("button", { name: "Ho finito l'esercizio" }).click();
  await answer(page, "100 m/s²");
  await expect(page.getByTestId("attempt-outcome")).toHaveText("Salvata qui. La controllo quando torna la rete.");
  await page.screenshot({ path: `${shotsDir}/i8-offline.png`, fullPage: true });
  await page.reload();
  await expect(page.getByTestId("attempt-answer")).toHaveText("100 m/s²");
  await page.getByRole("button", { name: "Ho scritto male" }).click();
  await answer(page, "4 m/s²");
  await page.getByRole("button", { name: "Da solo" }).click();

  await context.setOffline(false);
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  const h = await history(request);
  expect(h.attempts).toHaveLength(1);
  expect(h.counts).toMatchObject({ assessed: 1, correct: 1, wrong: 0, correctAlone: 1 });
});

test.describe("server non ancora aggiornato", () => {
  // In WebKit il service worker della build scavalcherebbe page.route.
  test.use({ serviceWorkers: "block" });

  test("server senza la migrazione 0016 · la domanda non compare e il resto dell'esercizio funziona", async ({ page }) => {
    await page.route("**/v1/**", async (route) => {
      const r = await route.fetch();
      const body = await r.text();
      await route.fulfill({ response: r, body: body.replace(/"attempts":\[[^\]]*\]/g, '"attempts":null') });
    });
    await studio(page);
    await finish(page);
    await expect(page.getByTestId("attempt")).toHaveCount(0);
    await page.getByLabel("Una domanda per il tutor (facoltativa)").fill("Come scelgo la formula?");
    await page.getByRole("button", { name: "Aggiungi la domanda" }).click();
    await expect(page.getByRole("checkbox")).not.toHaveCount(0);
    // Una risposta ancora in volo a pagina chiusa farebbe fallire la prova (visto in WebKit in CI).
    await page.unrouteAll({ behavior: "wait" });
  });
});

test("libro · solo un'autovalutazione, facoltativa e mai tra i risultati verificati", async ({ page, request }) => {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  const day = "2026-12-17"; // giovedì
  const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: 4, start: "15:00", end: "17:00", kind: "AVAILABLE" }] },
  });
  const c = await (await request.post("/v1/commitments", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { kind: "HOMEWORK", subject: "Fisica", title: "Esercizio sul libro", due: { kind: "KNOWN", date: "2026-12-18" },
      pages: { from: 88, to: 88 }, exercises: ["12"] },
  })).json();
  const plan = await (await request.post(`/v1/profiles/${pid}/plans/${day}/proposals`, {
    headers: { ...h, "Idempotency-Key": key() }, data: { items: [{ commitmentId: c.id, minutes: 25 }] },
  })).json();
  await request.post(`/v1/plans/${plan.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } });
  await page.goto("/");
  await page.evaluate((d) => { sessionStorage.clear(); localStorage.clear(); sessionStorage.setItem("passo.today.day", d); }, day);
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Inizia Fisica" }).click();
  await expect(page.getByRole("heading", { name: "Esercizio 12" })).toBeFocused();
  await page.getByRole("button", { name: /^Ho finito/ }).last().click();
  await expect(page.locator("#summary-title")).toBeFocused();

  const card = page.getByTestId("attempt");
  await expect(card.getByRole("textbox")).toHaveCount(0);
  await card.getByRole("button", { name: "In parte" }).click();
  await expect(card.getByRole("button", { name: "In parte" })).toHaveAttribute("aria-pressed", "true");
  await card.getByRole("button", { name: "Mi è riuscito", exact: true }).click();
  await expect(card.getByRole("button", { name: "In parte" })).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText("Secondo me: mi è riuscito (non verificato da Passo).")).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i8-libro.png`, fullPage: true });
  expect((await history(request)).counts.assessed).toBe(0);
});
