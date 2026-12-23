import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// CR-003 I7 · «Cosa sto imparando»: competenze di Fisica con un esercizio collegato e un obiettivo salvato.
// AL01 scelta, ricarica, esercizio esatto; AL02 il cambio profilo ripulisce la vista; AL03 il libro (I4) non cambia.

// Le risposte simulate con page.route in WebKit scavalcherebbero il service worker della build.
test.use({ serviceWorkers: "block" });

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
  resetHousehold("fam-2", true);
});

const ACC = "card-fis-ricavare-accelerazione";
const MASS = "card-fis-ricavare-massa";

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function studio(page: Page, actor = "profilo-a"): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page, actor);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Studio" })).toBeVisible();
}

async function openLearning(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Cosa sto imparando" }).click();
  await expect(page.getByRole("heading", { name: "Cosa sto imparando" })).toBeFocused();
  await expect(page.getByTestId(ACC)).toBeVisible();
}

async function profileId(request: APIRequestContext, h: Record<string, string>): Promise<string> {
  return (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
}

test("AL01 · scelgo «Ricavare l'accelerazione», ricarico, la ritrovo e Inizia apre l'esercizio esatto", async ({ page, request }) => {
  await studio(page);
  await expect(page.getByTestId("goal-line")).toHaveCount(0);
  await openLearning(page);
  await expect(page.locator("li.skill")).toHaveCount(3);
  await expect(page.locator("li.skill").getByText("Da provare")).toHaveCount(3);
  await expect(page.locator("li.skill").getByText("Sperimentale")).toHaveCount(3);
  await expect(page.getByTestId("learning")).not.toContainText(/%|punt|4 m\/s²/);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i7-competenze.png`, fullPage: true });

  await page.getByRole("button", { name: "Scegli come obiettivo: Ricavare l'accelerazione" }).click();
  await expect(page.getByTestId(ACC).getByRole("heading", { level: 3 })).toBeFocused();
  await expect(page.getByTestId(ACC)).toContainText("Il tuo obiettivo");

  await page.reload();
  await expect(page.getByTestId("goal-line")).toHaveText("Obiettivo: Ricavare l'accelerazione");
  await openLearning(page);
  await expect(page.getByTestId(ACC)).toContainText("Il tuo obiettivo");
  await expect(page.getByTestId(MASS)).not.toContainText("Il tuo obiettivo");
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/i7-obiettivo.png`, fullPage: true });

  // Da I9 un profilo nuovo trova prima la prova iniziale, che si può saltare.
  await page.getByTestId(ACC).getByRole("button", { name: "Salta la prova" }).click();
  await page.getByTestId(ACC).getByRole("button", { name: "Inizia: Forza e massa: trova l'accelerazione" }).click();
  await expect(page.locator("#step-title")).toBeFocused();
  await expect(page.getByTestId("statement"))
    .toHaveText("Una forza risultante di 20 N agisce su un corpo di 5 kg. Quanto vale l'accelerazione del corpo?");
  await page.screenshot({ path: `${shotsDir}/i7-esercizio.png`, fullPage: true });

  const h = await token(request);
  const open = await (await request.get(`/v1/profiles/${await profileId(request, h)}/sessions?open=true`, { headers: h })).json();
  expect(open.map((s: { exerciseId: string; planId: string | null }) => [s.exerciseId, s.planId]))
    .toEqual([["fis-newton-01", null]]);
});

test("con un lavoro aperto l'obiettivo non ne avvia un altro e una nota a metà non si perde", async ({ page }) => {
  await studio(page);
  await openLearning(page);
  await page.getByRole("button", { name: "Scegli come obiettivo: Ricavare la massa" }).click();
  await page.getByRole("button", { name: "Torna a Studio" }).click();
  await expect(page.getByRole("button", { name: "Cosa sto imparando" })).toBeFocused();
  await page.getByRole("button", { name: "Inizia: Forza e massa: trova l'accelerazione" }).click();
  await page.getByText("Nota privata (solo per te)").click();
  await page.getByLabel("Nota privata", { exact: true }).fill("a metà");

  await openLearning(page);
  await expect(page.getByTestId(MASS)).toContainText("Hai già «Forza e massa: trova l'accelerazione» aperto.");
  await expect(page.getByTestId(MASS).getByRole("button", { name: /^Inizia/ })).toHaveCount(0);
  await expect(page.getByTestId(ACC)).toContainText("Esercizio già aperto"); // un fatto, non un giudizio
  await page.getByRole("button", { name: "Torna al lavoro aperto" }).click();
  await expect(page.getByLabel("Nota privata", { exact: true })).toHaveValue("a metà");

  await openLearning(page);
  await page.getByRole("button", { name: "Togli obiettivo" }).click();
  await expect(page.getByRole("heading", { name: "Cosa sto imparando" })).toBeFocused();
  await expect(page.getByText("Il tuo obiettivo")).toHaveCount(0);
});

test("AL02 · esco ed entra un'altra famiglia: nessuna traccia dell'obiettivo; al ritorno c'è ancora", async ({ page }) => {
  await studio(page);
  await openLearning(page);
  await page.getByRole("button", { name: "Scegli come obiettivo: Ricavare l'accelerazione" }).click();
  await expect(page.getByTestId(ACC)).toContainText("Il tuo obiettivo");

  await page.getByRole("button", { name: "Esci" }).click();
  await login(page, "profilo-b");
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await openLearning(page);
  await expect(page.getByText("Il tuo obiettivo")).toHaveCount(0);
  await page.getByRole("button", { name: "Torna a Studio" }).click();
  await expect(page.getByTestId("goal-line")).toHaveCount(0);
  expect(await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).not.toContain("fis-ricavare");

  await page.getByRole("button", { name: "Esci" }).click();
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await expect(page.getByTestId("goal-line")).toHaveText("Obiettivo: Ricavare l'accelerazione");
});

test("AL03 · con un obiettivo di Fisica, il compito di Fisica sul libro resta sul libro", async ({ page, request }) => {
  const h = await token(request);
  const pid = await profileId(request, h);
  const day = "2026-12-17"; // giovedì
  const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;
  await request.put(`/v1/profiles/${pid}/learning/goal`, { headers: h, data: { skillId: "fis-ricavare-accelerazione" } });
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
  await expect(page.getByTestId("step")).toContainText("Apri il libro a pagina 88 e cerca l'esercizio 12.");
  await expect(page.getByTestId("goal-line")).toHaveText("Obiettivo: Ricavare l'accelerazione");
});

test("senza rete la scelta non si perde e si riprova; tastiera e tre formati senza scorrimento orizzontale", async ({ page }) => {
  await studio(page);
  await openLearning(page);
  await page.route("**/learning/goal", (r) => r.abort());
  const choose = page.getByRole("button", { name: "Scegli come obiettivo: Ricavare la massa" });
  await choose.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toHaveText("Per cambiare obiettivo serve la rete. Riprova quando torna.");
  await expect(page.getByText("Il tuo obiettivo")).toHaveCount(0);
  await page.unroute("**/learning/goal");
  await choose.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId(MASS)).toContainText("Il tuo obiettivo");
  await expect(page.getByRole("alert")).toHaveCount(0);

  for (const [width, height] of [[810, 1080], [1080, 810], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    expect(await axe(page)).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/i7-${width}x${height}.png`, fullPage: true });
  }
  await page.evaluate(() => { document.documentElement.dataset.textSize = "LARGE"; });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
});
