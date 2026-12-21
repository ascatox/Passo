import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Fase 3 (B11, B12): piano proposto, riordinato, rifiutato, accettato; «Ho finito» e ripianificazione T03,
// tutto da tastiera (Invio sui pulsanti, focus gestito dopo ogni azione).

const DAY = "2026-12-17"; // giovedì

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

/** Disponibilità del giovedì e tre attività senza scadenza, come in Baseline T03. */
async function setupT03(request: APIRequestContext, slots: object[]): Promise<void> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  const put = await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) }, data: { slots },
  });
  expect(put.status()).toBe(200);
  for (const subject of ["Matematica", "Fisica", "Storia"]) {
    const d = await (await request.post("/v1/drafts", {
      headers: { ...h, "Idempotency-Key": key() },
      data: { fields: { kind: "STUDY", subject, title: `${subject} di oggi`, due: { kind: "NONE" } } },
    })).json();
    const r = await request.post(`/v1/drafts/${d.id}/confirm`, {
      headers: { ...h, "Idempotency-Key": key(), "If-Match": String(d.version) },
    });
    expect(r.status()).toBe(200);
  }
}

async function openToday(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Oggi" }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeFocused();
  await page.getByLabel("Giorno").fill(DAY);
  await expect(page.getByTestId("availability")).toBeVisible();
  // Piano UX I3: il piano pronto è in alto; le scelte dettagliate si aprono con «Modifica».
  await page.getByRole("button", { name: "Modifica", exact: true }).press("Enter");
  await expect(page.getByRole("heading", { name: "Prepara il piano" })).toBeFocused();
}

async function fillCandidates(page: Page): Promise<void> {
  for (const [subject, minutes, split] of [["Matematica", "25", false], ["Fisica", "25", false],
    ["Storia", "20", true]] as const) {
    await page.getByLabel(`Minuti per ${subject}`).fill(minutes);
    const box = page.getByLabel(`Si può dividere (${subject})`);
    if ((await box.isChecked()) !== split) await box.press("Space");
    await expect(box).toBeChecked({ checked: split });
  }
}

const rows = (page: Page, id: string) => page.getByTestId(id).getByTestId("plan-block");

test("B12 · T03 da tastiera: proponi, riordina, rifiuta, accetta, Ho finito, cosa cambia", async ({ page, request }) => {
  await fresh(page);
  await setupT03(request, [{ weekday: 4, start: "15:00", end: "16:30", kind: "AVAILABLE" }]);
  await openToday(page);
  await expect(page.getByTestId("availability")).toContainText("15:00–16:30");
  await expect(page.getByTestId("candidate")).toHaveCount(3);
  await fillCandidates(page);

  await page.getByRole("button", { name: "Proponi il piano" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Proposta di piano" })).toBeFocused();
  await expect(rows(page, "proposal-blocks")).toHaveText([
    /15:00–15:25Matematica · 25 minuti/, /15:25–15:30Pausa · 5 minuti/, /15:30–15:55Fisica/, /15:55–16:00Pausa/,
    /16:00–16:20Storia · 20 minuti/, /16:20–16:30Margine · 10 minuti/]);
  await expect(page.getByTestId("active")).toHaveCount(0); // niente è attivo senza conferma
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b12-proposta.png`, fullPage: true });

  // Riordino da tastiera: Storia sale due volte, il focus resta sul controllo della stessa attività.
  await page.getByRole("button", { name: "Su: sposta Storia prima" }).press("Enter");
  await expect(page.getByTestId("order").getByRole("listitem")).toHaveText([/Matematica/, /Storia/, /Fisica/]);
  await expect(page.getByRole("button", { name: "Su: sposta Storia prima" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("order").getByRole("listitem")).toHaveText([/Storia/, /Matematica/, /Fisica/]);
  await expect(page.getByRole("button", { name: "Giù: sposta Storia dopo" })).toBeFocused();
  await expect(rows(page, "proposal-blocks").first()).toContainText("15:00–15:20Storia");
  await expect(rows(page, "proposal-blocks").first()).toContainText("Ordine scelto da te");

  await page.getByRole("button", { name: "Rifiuta" }).press("Enter");
  await expect(page.getByTestId("proposal")).toHaveCount(0);
  await expect(page.getByTestId("active")).toHaveCount(0);
  await expect(page.getByRole("status")).toHaveText("Proposta rifiutata.");

  // Nuova proposta nell'ordine per scadenza, poi conferma esplicita.
  await fillCandidates(page);
  await page.getByRole("button", { name: "Proponi il piano" }).press("Enter");
  await page.getByRole("button", { name: "Accetta il piano" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Piano di oggi" })).toBeFocused();
  await expect(rows(page, "active-blocks")).toHaveCount(6);

  // Matematica finita alle 15:25, Fisica alle 16:15 (20 minuti in più).
  await page.getByRole("button", { name: "Ho finito Matematica" }).press("Enter");
  await expect(page.getByLabel("Finito alle")).toBeFocused();
  await page.getByLabel("Finito alle").fill("15:25");
  await page.getByRole("button", { name: "Conferma Matematica" }).press("Enter");
  await expect(page.getByLabel("Ripianifica dalle")).toBeFocused();
  await page.getByRole("button", { name: "Ho finito Fisica" }).press("Enter");
  await page.getByLabel("Finito alle").fill("16:15");
  await page.getByRole("button", { name: "Conferma Fisica" }).press("Enter");
  await expect(rows(page, "active-blocks").nth(2)).toContainText("Fisica · 25 minuti · fatto alle 16:15");

  await page.getByLabel("Ripianifica dalle").fill("16:15");
  await page.getByRole("button", { name: "Mostra cosa cambia" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Proposta: cosa cambia" })).toBeFocused();
  await expect(page.getByTestId("changes")).toContainText("Storia: 16:20–16:30, 10 minuti in meno oggi.");
  await expect(page.getByTestId("changes")).toContainText("Pause: 16:15–16:20 (prima 15:55–16:00).");
  await expect(page.getByTestId("changes")).toContainText("Margine di fine giornata usato: 10 minuti.");
  await expect(page.getByTestId("carry")).toHaveText(
    "Storia: 10 minuti da recuperare. Proposta: giovedì 24 dicembre 2026.");
  // Nessun cambio senza conferma: il piano attivo ha ancora Storia alle 16:00.
  await expect(rows(page, "active-blocks").nth(4)).toContainText("16:00–16:20Storia");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b12-cosa-cambia.png`, fullPage: true });

  await page.getByRole("button", { name: "Accetta le modifiche" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Piano di oggi" })).toBeFocused();
  await expect(rows(page, "active-blocks")).toHaveText([
    /15:00–15:25Matematica.*fatto/, /15:25–15:30Pausa.*fatto/, /15:30–16:15Fisica.*fatto/, /16:15–16:20Pausa/,
    /16:20–16:30Storia · 10 minuti/]);
  await page.screenshot({ path: `${shotsDir}/b12-piano-aggiornato.png`, fullPage: true });
});

test("B12 · T03b: blocco fissato inserito da tastiera e indisponibilità nel piano", async ({ page, request }) => {
  await fresh(page);
  await setupT03(request, [{ weekday: 4, start: "15:00", end: "17:00", kind: "AVAILABLE" },
    { weekday: 4, start: "16:20", end: "16:35", kind: "UNAVAILABLE" }]);
  await openToday(page);
  await expect(page.getByTestId("availability")).toContainText("non disponibile 16:20–16:35");
  await fillCandidates(page);
  await page.getByRole("button", { name: "Aggiungi un blocco fissato" }).press("Enter");
  await expect(page.getByLabel("Che cosa (fissato 1)")).toBeFocused();
  await page.keyboard.type("Inglese");
  await page.getByLabel("Dalle (fissato 1)").fill("16:35");
  await page.getByLabel("Alle (fissato 1)", { exact: true }).fill("16:50");
  await page.getByRole("button", { name: "Proponi il piano" }).press("Enter");
  await expect(rows(page, "proposal-blocks")).toHaveText([
    /15:00–15:25Matematica/, /15:25–15:30Pausa/, /15:30–15:55Fisica/, /15:55–16:00Pausa/, /16:00–16:20Storia/,
    /16:20–16:35Non disponibile/, /16:35–16:50Inglese \(fissato\)/, /16:50–17:00Margine/]);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b12-t03b-proposta.png`, fullPage: true });
});
