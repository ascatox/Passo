import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { fresh, login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Piano UX I1 · «Posso interrompermi senza perdere le scelte». Le scelte del piano in preparazione restano quando si
// cambia schermata o giorno, non passano a un'altra famiglia, non tornano dopo un piano accettato.

const DAY = "2026-12-17"; // giovedì
const NEXT = "2026-12-18";

// Il service worker della build serve le richieste senza passare da page.route in WebKit (come B25 in fase7):
// queste prove simulano risposte e errori di rete, quindi lo si esclude.
test.use({ serviceWorkers: "block" });

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
  resetHousehold("fam-2", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

/** Giovedì 15:00–18:30 disponibile e tre attività senza scadenza. */
async function setup(request: APIRequestContext): Promise<void> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  const put = await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: 4, start: "15:00", end: "18:30", kind: "AVAILABLE" }] },
  });
  expect(put.status()).toBe(200);
  for (const subject of ["Fisica", "Inglese", "Storia"]) {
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

async function tab(page: Page, name: string): Promise<void> {
  await page.getByRole("button", { name, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

async function openDay(page: Page, day = DAY): Promise<void> {
  await tab(page, "Oggi");
  await page.getByLabel("Giorno").fill(day);
  await expect(page.getByTestId("availability")).toBeVisible();
  // Piano UX I3: con scelte riprese il modulo è già aperto, altrimenti si apre con «Modifica».
  const edit = page.getByRole("button", { name: "Modifica", exact: true });
  await expect(edit.or(page.getByTestId("plan-form"))).toBeVisible();
  if (await edit.isVisible()) await edit.click();
  await expect(page.getByTestId("candidate")).toHaveCount(3);
}

/** Le quattro scelte della prima dimostrazione. */
async function choose(page: Page): Promise<void> {
  await page.getByLabel("Minuti per Fisica").fill("45");
  await page.getByTestId("candidate").filter({ hasText: "Inglese" }).getByRole("checkbox").first().uncheck();
  await page.getByLabel("Si può dividere (Fisica)").uncheck();
  await page.getByRole("button", { name: "Aggiungi un blocco fissato" }).click();
  await page.getByLabel("Che cosa (fissato 1)").fill("Dentista");
  await page.getByLabel("Dalle (fissato 1)", { exact: true }).fill("17:00");
  await page.getByLabel("Alle (fissato 1)", { exact: true }).fill("17:30");
}

async function expectChosen(page: Page): Promise<void> {
  await expect(page.getByLabel("Minuti per Fisica")).toHaveValue("45");
  await expect(page.getByTestId("candidate").filter({ hasText: "Inglese" }).getByRole("checkbox").first()).not.toBeChecked();
  await expect(page.getByLabel("Si può dividere (Fisica)")).not.toBeChecked();
  await expect(page.getByLabel("Che cosa (fissato 1)")).toHaveValue("Dentista");
  await expect(page.getByLabel("Dalle (fissato 1)", { exact: true })).toHaveValue("17:00");
  await expect(page.getByLabel("Alle (fissato 1)", { exact: true })).toHaveValue("17:30");
}

async function expectDefaults(page: Page): Promise<void> {
  await expect(page.getByLabel("Minuti per Fisica")).toHaveValue("25");
  await expect(page.getByTestId("candidate").filter({ hasText: "Inglese" }).getByRole("checkbox").first()).toBeChecked();
  await expect(page.getByLabel("Si può dividere (Fisica)")).toBeChecked();
  await expect(page.getByTestId("pinned-row")).toHaveCount(0);
  await expect(page.getByTestId("plan-restored")).toHaveCount(0);
}

const drafts = (page: Page) => page.evaluate(() =>
  Object.keys(sessionStorage).filter((k) => k.startsWith("passo.planDraft.")));

test("UX01 · quattro scelte, Agenda e ritorno: tutto come prima", async ({ page, request }) => {
  await fresh(page);
  await setup(request);
  await openDay(page);
  await expectDefaults(page);
  await choose(page);
  await page.screenshot({ path: `${shotsDir}/ux01-scelte.png`, fullPage: true });

  await tab(page, "Agenda");
  await tab(page, "Studio");
  await openDay(page);
  await expect(page.getByTestId("plan-restored")).toHaveText("Ho ripreso le scelte che stavi preparando.");
  await expectChosen(page);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/ux01-ritorno.png`, fullPage: true });

  // «Ricomincia» è lo scarto esplicito: valori proposti e nessuna bozza salvata.
  await page.getByTestId("plan-start-over").click();
  await expectDefaults(page);
  expect(await drafts(page)).toEqual([]);
});

test("UX02 · un giorno non eredita le scelte di un altro; un'altra famiglia non vede nulla", async ({ page, request }) => {
  await fresh(page);
  await setup(request);
  await openDay(page);
  await choose(page);

  await page.getByLabel("Giorno").fill(NEXT);
  await expect(page.getByTestId("plan-form")).toHaveCount(0); // nessuna scelta ripresa: c'è il piano pronto
  await page.getByRole("button", { name: "Modifica", exact: true }).click();
  await expect(page.getByTestId("candidate")).toHaveCount(3);
  await expectDefaults(page);
  await page.getByLabel("Giorno").fill(DAY);
  await expectChosen(page);

  // Anche dopo un ricaricamento della scheda.
  await page.reload();
  await openDay(page);
  await expectChosen(page);

  // Un impegno cambiato (versione diversa): la sua scelta non torna e lo si dice.
  await page.route("**/v1/profiles/*/plans/" + DAY, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    for (const c of body.candidates) if (c.subject === "Inglese") c.version += 1;
    await route.fulfill({ response: res, json: body });
  });
  await tab(page, "Agenda");
  await openDay(page);
  await expect(page.getByTestId("plan-restored")).toContainText("tranne Inglese");
  await expect(page.getByLabel("Minuti per Fisica")).toHaveValue("45");
  await expect(page.getByTestId("candidate").filter({ hasText: "Inglese" }).getByRole("checkbox").first()).toBeChecked();
  await page.unroute("**/v1/profiles/*/plans/" + DAY);

  // Uscita e accesso con la famiglia 2 nella stessa scheda: nessuna scelta precedente.
  await page.getByRole("button", { name: "Esci" }).click();
  await expect(page.getByRole("heading", { name: "Accedi a Passo" })).toBeVisible();
  expect(await drafts(page)).toEqual([]);
  await login(page, "profilo-b");
  await expect(page.getByTestId("who")).toContainText("Famiglia di prova 2");
  await tab(page, "Oggi");
  await page.getByLabel("Giorno").fill(DAY);
  await expect(page.getByTestId("availability")).toBeVisible();
  await expect(page.getByTestId("candidate")).toHaveCount(0);
  await expect(page.getByTestId("pinned-row")).toHaveCount(0);
  await expect(page.getByTestId("plan-restored")).toHaveCount(0);
  await expect(page.getByText("Dentista")).toHaveCount(0);
  await page.screenshot({ path: `${shotsDir}/ux02-famiglia-2.png`, fullPage: true });
});

test("UX03 · errore di rete, nuovo tentativo, piano accettato una volta e bozza pulita", async ({ page, request }) => {
  await fresh(page);
  await setup(request);
  await openDay(page);
  await choose(page);

  let proposals = 0;
  await page.route("**/v1/profiles/*/plans/*/proposals", async (route) => {
    proposals += 1;
    if (proposals === 1) await route.abort("internetdisconnected");
    else await route.continue();
  });
  await page.getByRole("button", { name: "Proponi il piano" }).click();
  await expect(page.getByRole("alert")).toHaveText("Non riesco a raggiungere Passo. Riprova tra poco.");
  await expectChosen(page); // niente perso
  await tab(page, "Agenda");
  await openDay(page);
  await expectChosen(page);

  await page.getByRole("button", { name: "Proponi il piano" }).click();
  await expect(page.getByRole("heading", { name: "Proposta di piano" })).toBeVisible();
  const blocks = page.getByTestId("proposal-blocks").getByTestId("plan-block");
  await expect(blocks.filter({ hasText: "Fisica" })).toHaveCount(1);
  await expect(blocks.filter({ hasText: "Fisica" })).toContainText("45 minuti");
  await expect(blocks.filter({ hasText: "Inglese" })).toHaveCount(0);
  await expect(blocks.filter({ hasText: "Dentista (fissato)" })).toContainText("17:00–17:30");

  await page.getByRole("button", { name: "Accetta il piano" }).click();
  await expect(page.getByTestId("active")).toBeVisible();
  expect(await drafts(page)).toEqual([]);

  // Un solo piano attivo, nessuna proposta in sospeso, e al ritorno nessun ripristino obsoleto.
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const day = await (await request.get(`/v1/profiles/${me.profiles[0].id}/plans/${DAY}`, { headers: h })).json();
  expect(day.proposal).toBeNull();
  expect(day.active.blocks.filter((b: { label: string | null }) => b.label === "Fisica")).toHaveLength(1);
  await tab(page, "Agenda");
  await tab(page, "Oggi");
  await expect(page.getByTestId("active")).toBeVisible();
  await page.getByRole("button", { name: "Rifai il piano del giorno" }).click();
  await expect(page.getByTestId("plan-restored")).toHaveCount(0);
  await expect(page.getByTestId("pinned-row")).toHaveCount(0);
  await page.screenshot({ path: `${shotsDir}/ux03-dopo-accettazione.png`, fullPage: true });
});
