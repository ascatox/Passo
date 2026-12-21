import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Fase 4 (B13, B14, B17): esercizio 20 N / 5 kg con passaggi e aiuti curati, pausa e ripresa anche offline,
// riepilogo selettivo. Tutto da tastiera; nessun timer a schermo.

const DAY = "2026-12-17"; // giovedì
const EX1 = "Forza e massa: trova l'accelerazione";

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function openStudy(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Studio" }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Studio" })).toBeFocused();
}

async function startEx1(page: Page): Promise<void> {
  await page.getByRole("button", { name: `Inizia: ${EX1}` }).press("Enter");
  await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeFocused();
}

async function openHelp(page: Page, kind: string): Promise<void> {
  await page.getByRole("button", { name: "Mi sono bloccato" }).press("Enter");
  await page.getByRole("group", { name: /Che aiuto vuoi/ }).getByRole("button", { name: kind, exact: true }).press("Enter");
  await expect(page.getByTestId("help").getByRole("heading")).toBeFocused();
}

async function apiSession(request: APIRequestContext) {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const open = await (await request.get(`/v1/profiles/${me.profiles[0].id}/sessions?open=true`, { headers: h }))
    .json();
  return open[0];
}

test("B13 · T04 da tastiera: 20 N / 5 kg, indizio alla fase 2, pausa, chiusura, Riprendi", async ({ page, request }) => {
  await fresh(page);
  await openStudy(page);
  await startEx1(page);
  await expect(page.getByTestId("statement")).toHaveText(
    "Una forza risultante di 20 N agisce su un corpo di 5 kg. Quanto vale l'accelerazione del corpo?");
  await expect(page.getByTestId("step")).toContainText("Passaggio 1 di 4");
  await expect(page.getByTestId("help")).toHaveCount(0); // l'indizio è opzionale: niente si apre da solo

  // Primo indizio: la domanda guida della Baseline, mai il risultato.
  await openHelp(page, "Indizio");
  await expect(page.getByTestId("help")).toContainText("Scheda Passo");
  await expect(page.getByTestId("help-text")).toHaveText("Quale grandezza si misura in newton?");
  await expect(page.locator("main")).not.toContainText("4 m/s");
  // Aiuto umano sempre raggiungibile, in qualsiasi ordine.
  await page.getByRole("button", { name: "Mi sono bloccato" }).press("Enter");
  await expect(page.getByRole("button", { name: "Chiedi a una persona" })).toBeVisible();
  await page.getByRole("button", { name: "Mi sono bloccato" }).press("Enter");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b13-indizio.png`, fullPage: true });

  await page.getByRole("button", { name: "Ho finito questo passaggio" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Scegli la formula" })).toBeFocused();
  await expect(page.getByTestId("help")).toHaveCount(0);
  await openHelp(page, "Indizio");
  await expect(page.getByTestId("help-text")).toHaveText("È la seconda legge della dinamica, quella di Newton.");

  await page.getByRole("button", { name: "Pausa" }).press("Enter");
  await expect(page.getByRole("button", { name: "Riprendi" })).toBeFocused();
  await expect(page.getByTestId("resume-point")).toHaveText(
    "Riprenderai da: passaggio 2 di 4 · Scegli la formula, con l'aiuto «Indizio» aperto.");
  await expect(page.locator("main")).not.toContainText(/\d+:\d\d|minuti di studio/); // nessun timer (RN02)
  await expect.poll(async () => (await apiSession(request))?.state).toBe("PAUSED");

  // Chiusura e riapertura della scheda.
  await page.reload();
  await expect(page.getByTestId("paused")).toBeVisible();
  await expect(page.getByTestId("resume-point")).toContainText("Scegli la formula");
  await page.getByRole("button", { name: "Riprendi" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Scegli la formula" })).toBeFocused();
  await expect(page.getByTestId("help-text")).toHaveText("È la seconda legge della dinamica, quella di Newton.");
  await expect(page.getByTestId("step")).toContainText("Passaggio 2 di 4");
  const s = await (async () => {
    await expect.poll(async () => (await apiSession(request))?.state).toBe("ACTIVE");
    return apiSession(request);
  })();
  expect(s).toMatchObject({ currentStepId: "formula", stepsDone: ["dati"],
    visibleHelp: { stepId: "formula", kind: "HINT" } });
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b13-ripresa.png`, fullPage: true });
});

test("B14 · senza rete: aiuto, pausa, chiusura e riapertura offline, Riprendi, poi invio della coda",
  async ({ page, context, request, browserName }) => {
    // WebKit di Playwright non equivale a Safari su iPad (L11) e non è installato qui: la prova offline su iPad
    // resta manuale (rapporto della Fase 4). Su Chromium la prova è completa.
    test.skip(browserName !== "chromium", "Prova offline automatica solo su Chromium");
    await fresh(page);
    // La riapertura offline richiede il service worker, presente solo nella build (make up o vite preview).
    const sw = await page.evaluate(async () => {
      if (!("serviceWorker" in navigator) || !(await navigator.serviceWorker.getRegistration())) return false;
      await navigator.serviceWorker.ready;
      return true;
    });
    test.skip(!sw, "Service worker assente: server di sviluppo. Usa PASSO_E2E_BASE_URL su una build.");
    await page.reload(); // la pagina passa sotto il controllo del service worker
    await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true);

    await openStudy(page);
    await startEx1(page);
    await page.getByRole("button", { name: "Ho finito questo passaggio" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Scegli la formula" })).toBeFocused();

    await context.setOffline(true);
    await openHelp(page, "Formula");
    await expect(page.getByTestId("help-text")).toHaveText("F = m × a (forza = massa per accelerazione).");
    await page.getByRole("button", { name: "Pausa" }).press("Enter");
    await expect(page.getByTestId("offline")).toContainText("modifiche in attesa");

    await page.reload(); // riapertura senza rete: app dal service worker, sessione da IndexedDB
    await expect(page.getByRole("button", { name: "Studio" })).toHaveAttribute("aria-current", "page");
    await expect(page.getByTestId("paused")).toBeVisible();
    await expect(page.getByTestId("resume-point")).toHaveText(
      "Riprenderai da: passaggio 2 di 4 · Scegli la formula, con l'aiuto «Formula» aperto.");
    await page.getByRole("button", { name: "Riprendi" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Scegli la formula" })).toBeFocused();
    await expect(page.getByTestId("help-text")).toHaveText("F = m × a (forza = massa per accelerazione).");
    await page.screenshot({ path: `${shotsDir}/b14-offline.png`, fullPage: true });
    // Sul server la sessione è ancora al passaggio prima della rete.
    await context.setOffline(false);
    await expect(page.getByTestId("offline")).toHaveCount(0);
    const s = await apiSession(request);
    expect(s).toMatchObject({ state: "ACTIVE", currentStepId: "formula", stepsDone: ["dati"],
      visibleHelp: { stepId: "formula", kind: "FORMULA" } });
    expect(s.openedHelps).toEqual([{ stepId: "formula", kind: "FORMULA" }]);
  });

async function setupPlan(request: APIRequestContext): Promise<void> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: 4, start: "15:00", end: "16:30", kind: "AVAILABLE" }] },
  });
  const ids: string[] = [];
  for (const subject of ["Fisica", "Storia"]) {
    const d = await (await request.post("/v1/drafts", {
      headers: { ...h, "Idempotency-Key": key() },
      data: { fields: { kind: "STUDY", subject, title: `${subject} di oggi`, due: { kind: "NONE" } } },
    })).json();
    const c = await (await request.post(`/v1/drafts/${d.id}/confirm`, {
      headers: { ...h, "Idempotency-Key": key(), "If-Match": String(d.version) },
    })).json();
    ids.push(c.commitment.id);
  }
  const plan = await (await request.post(`/v1/profiles/${pid}/plans/${DAY}/proposals`, {
    headers: { ...h, "Idempotency-Key": key() },
    data: { items: ids.map((id) => ({ commitmentId: id, minutes: 25, splittable: false })), order: "AS_GIVEN" },
  })).json();
  const r = await request.post(`/v1/plans/${plan.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } });
  expect(r.status()).toBe(200);
}

test("B17 · dal piano di Oggi all'esercizio, domanda e nota privata, riepilogo selettivo", async ({ page, request }) => {
  await fresh(page);
  await setupPlan(request);
  await page.getByRole("button", { name: "Oggi" }).press("Enter");
  await page.getByLabel("Giorno").fill(DAY);
  await page.getByRole("button", { name: "Inizia Fisica" }).press("Enter");
  // Piano UX I4: Inizia apre il lavoro del blocco sul libro; l'esercizio guidato di Passo è una scelta esplicita.
  await expect(page.getByTestId("step")).toBeVisible();
  await page.getByTestId("guided-instead").press("Enter");
  await expect(page.getByRole("heading", { name: "Scegli un esercizio guidato" })).toBeFocused();
  await expect(page.getByTestId("from-plan")).toHaveText("Per il blocco «Fisica» del piano di oggi.");
  await startEx1(page);

  // Nota privata e domanda per il tutor (aiuto umano).
  await page.getByText("Nota privata (solo per te)").press("Enter");
  await page.getByLabel("Nota privata", { exact: true }).fill("Oggi ero stanco: nota segreta");
  await page.getByRole("button", { name: "Salva la nota" }).press("Enter");
  await openHelp(page, "Chiedi a una persona");
  await page.getByLabel("La tua domanda").fill("Perché N diviso kg dà m/s²?");
  await page.getByRole("button", { name: "Salva la domanda" }).press("Enter");
  await page.getByRole("button", { name: "Ho finito questo passaggio" }).press("Enter");
  // Il fuoco passa al nuovo passaggio: solo dopo si preme il pulsante successivo, come farebbe chi usa la tastiera.
  await expect(page.getByRole("heading", { name: "Scegli la formula" })).toBeFocused();
  await page.getByRole("button", { name: "Ho finito l'esercizio" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Riepilogo" })).toBeFocused();

  // Famiglia: nota privata e domanda non selezionate (T08 a).
  const items = page.getByTestId("summary").getByRole("checkbox");
  await expect(items).toHaveCount(6); // fatto, da fare, aiuti, tempo, nota privata, domanda
  await expect(page.getByRole("checkbox", { name: /Nota privata/ })).not.toBeChecked();
  await expect(page.getByRole("checkbox", { name: /Domanda/ })).not.toBeChecked();
  await page.getByRole("button", { name: "Mostra l'anteprima" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Anteprima per la famiglia" })).toBeFocused();
  const preview = page.getByTestId("preview");
  await expect(preview).toContainText("1 passaggio su 4: «Trova i dati».");
  await expect(preview).toContainText("Nel piano di oggi restano: Storia");
  await expect(preview).not.toContainText("segreta");
  await expect(preview).not.toContainText("Perché");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b17-riepilogo-famiglia.png`, fullPage: true });

  // Tutor: la domanda c'è, la nota privata no.
  await page.getByRole("radio", { name: "Tutor" }).check();
  await expect(page.getByRole("checkbox", { name: /Domanda/ })).toBeChecked();
  await page.getByRole("button", { name: "Mostra l'anteprima" }).press("Enter");
  await expect(page.getByTestId("preview")).toContainText("Perché N diviso kg dà m/s²?");
  await expect(page.getByTestId("preview")).not.toContainText("segreta");

  // Il blocco del piano è «in corso»; si chiude con Ho finito in Oggi.
  await page.getByRole("button", { name: "Torna a Oggi" }).press("Enter");
  await expect(page.getByTestId("active-blocks").getByTestId("plan-block").first()).toContainText("in corso");
});
