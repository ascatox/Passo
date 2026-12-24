import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shiftStudy, shotsDir, token } from "./helpers";

// CR-003 I9 · «Il prossimo passo»: prova iniziale (due domande, si salta), AL07 sequenza della sezione 6, AL08 errore
// ripetuto e rettifica. I giorni passati si ottengono spostando indietro le prove sintetiche nel database locale.

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const CARD = "card-fis-ricavare-accelerazione";
const NEXT = "next-fis-ricavare-accelerazione";
const HEAD = `#${NEXT}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function learning(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Cosa sto imparando" }).click();
  await expect(page.getByTestId(CARD)).toBeVisible();
}

async function goal(request: APIRequestContext): Promise<{ h: Record<string, string>; pid: string }> {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  await request.put(`/v1/profiles/${pid}/learning/goal`, { headers: h, data: { skillId: "fis-ricavare-accelerazione" } });
  return { h, pid };
}

/** Una prova già fatta, tramite l'API. */
async function solved(request: APIRequestContext, exerciseId: string, daysAgo: number, attempt: object): Promise<void> {
  const { h, pid } = await goal(request);
  const s = await (await request.post("/v1/sessions", {
    headers: { ...h, "Idempotency-Key": `e2e-${crypto.randomUUID()}` }, data: { profileId: pid, exerciseId },
  })).json();
  const ev = (seq: number, type: string, more = {}) => ({ eventId: crypto.randomUUID(), seq, type, at: s.startedAt, ...more });
  const r = await request.post(`/v1/sessions/${s.id}/events`, { headers: h, data: { events: [
    ev(1, "FINISH"), ev(2, "ATTEMPT_SAVED", { attempt: { attemptId: crypto.randomUUID(), ...attempt } })] } });
  expect(r.ok()).toBe(true);
  if (daysAgo) shiftStudy(s.id, daysAgo);
}

async function answer(page: Page, text: string): Promise<void> {
  await page.getByRole("button", { name: "Ho finito l'esercizio" }).click();
  await page.getByTestId("attempt").getByRole("textbox").fill(text);
  await page.getByRole("button", { name: "Controlla" }).click();
}

test("prova iniziale · due domande brevi della stessa difficoltà, poi una proposta con il motivo", async ({ page, request }) => {
  await goal(request);
  await learning(page);
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: una breve prova iniziale");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i9-prova-iniziale.png`, fullPage: true });
  await page.getByRole("button", { name: "Inizia la prova" }).click();
  await expect(page.getByTestId("statement")).toContainText("Una slitta di 3 kg");
  await expect(page.getByTestId("help-text")).toHaveCount(0); // aiuti chiusi, ma ci sono
  await expect(page.getByRole("button", { name: "Mi sono bloccato" })).toBeVisible();
  await answer(page, "54 m/s²");
  await expect(page.getByText("Può essere andata così: hai moltiplicato la forza per la massa?")).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i9-ipotesi.png`, fullPage: true });
  await page.getByRole("button", { name: "Sì, è andata così" }).click();
  await page.getByRole("button", { name: "Da solo" }).click();
  await page.getByRole("button", { name: "Vedi il prossimo passo" }).click();

  await expect(page.getByTestId(NEXT).getByText("Domanda 2 di 2.")).toBeVisible();
  await page.getByRole("button", { name: "Vai alla domanda 2" }).click();
  await expect(page.getByTestId("statement")).toContainText("scatola di 5 kg");
  await answer(page, "7 m/s²");
  await expect(page.getByTestId("attempt-outcome")).toHaveText("È giusta.");
  await page.getByRole("button", { name: "Salta" }).click();
  await page.getByRole("button", { name: "Vedi il prossimo passo" }).click();

  // Regola 6: manca come ci sono arrivato. Rispondo dalla proposta e la proposta cambia.
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: come ci sei arrivato?");
  await page.getByTestId(NEXT).getByRole("button", { name: "Rispondi" }).click();
  await page.getByTestId(NEXT).getByRole("button", { name: "Da solo" }).click();
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: una prova in un altro giorno");
  await expect(page.getByTestId(NEXT)).toContainText("Te lo propongo per domani, ma puoi farlo quando vuoi");
  await expect(page.getByTestId("learning")).not.toContainText("%");
});

test("prova iniziale · la salto e la proposta è il primo esercizio; dopo una ricarica resta saltata", async ({ page, request }) => {
  await goal(request);
  await learning(page);
  await page.getByRole("button", { name: "Salta la prova" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(HEAD)).toBeFocused();
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: il primo esercizio");
  await learning(page);
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: il primo esercizio");
  await page.getByRole("button", { name: "Inizia: Forza e massa: trova l'accelerazione" }).click();
  await expect(page.getByTestId("statement")).toContainText("20 N");
});

test("AL07 · tre giorni della sezione 6: sfida con la domanda sulla risultante; la sfida fallita non toglie il livello", async ({ page, request }) => {
  await solved(request, "fis-newton-01", 2, { answer: "4 m/s²", autonomy: "WITH_HINT" });
  await solved(request, "fis-acc-02", 1, { answer: "6 m/s²", autonomy: "ALLOWED_TOOLS", tools: ["FORMULARY"] });
  await solved(request, "fis-acc-03", 0, { answer: "7 m/s²", autonomy: "ALONE" });
  await learning(page);
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: una sfida, se ti va");
  await expect(page.getByTestId("next-reason")).toContainText("senza suggerimenti in giorni diversi");
  await expect(page.getByTestId(NEXT)).toContainText("Prima può servire una domanda su: riconoscere la forza risultante.");
  await page.getByTestId(CARD).getByText("Le mie prove").click();
  await expect(page.getByTestId("skill-counts")).toContainText("Giuste: 3 su 3. Giuste da solo o con il formulario: 2 su 3.");
  for (const [width, height] of [[810, 1080], [1080, 810], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    expect(await axe(page)).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/i9-sfida-${width}x${height}.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1080, height: 810 });
  await page.getByRole("button", { name: "Prova la sfida: Sfida: due forze su un carrello" }).click();
  await answer(page, "8 m/s²");
  await page.getByRole("button", { name: "Non lo so" }).click();
  await page.getByRole("button", { name: "Da solo" }).click();
  await page.getByRole("button", { name: "Vedi il prossimo passo" }).click();
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: un esercizio al tuo livello");
  await page.getByTestId(CARD).getByText("Le mie prove").click();
  await expect(page.getByTestId("skill-counts")).toContainText("Giuste: 3 su 3.");
  await expect(page.getByTestId(CARD).locator("li").first()).toContainText("sfida, contata a parte");
});

test("AL08 · stesso errore confermato in due giorni: spiegazione diversa; correggo la risposta e la proposta cambia", async ({ page, request }) => {
  await solved(request, "fis-newton-01", 1, { answer: "100 m/s²", autonomy: "ALONE", errorConfirmed: true });
  await solved(request, "fis-acc-02", 0, { answer: "54 m/s²", autonomy: "ALONE", errorConfirmed: true });
  await learning(page);
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: vediamolo in un altro modo");
  await expect(page.getByTestId("next-explanation")).toContainText("quello con più massa accelera meno");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i9-spiegazione.png`, fullPage: true });

  await page.getByTestId(CARD).getByText("Le mie prove").click();
  await page.getByRole("button", { name: "Rivedi la risposta «54 m/s²»" }).click();
  await page.getByRole("button", { name: "Ho scritto male" }).click();
  await page.getByTestId("attempt").getByRole("textbox").fill("6 m/s²");
  await page.getByRole("button", { name: "Controlla" }).click();
  await expect(page.locator(HEAD)).toHaveText("Il prossimo passo: una prova in un altro giorno");
  await expect(page.getByTestId("next-explanation")).toHaveCount(0);
});
