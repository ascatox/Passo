import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Smartphone (390×844): barra in basso al posto di quella laterale, nessuno scorrimento orizzontale,
// axe senza violazioni e la barra non copre i comandi (la pagina ha spazio in fondo).
const DAY = "2026-12-17";
const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;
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
  expect((await request.post(`/v1/plans/${plan.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } }))
    .status()).toBe(200);
}
test.beforeEach(() => { setFault(null); resetHousehold("fam-1", true); });
test("Telefono · barra in basso, niente scorrimento orizzontale, axe su ogni schermata", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await fresh(page);
  await setupPlan(request);
  const check = async (name: string) => {
    expect(await page.evaluate(() => document.documentElement.scrollWidth), `larghezza · ${name}`).toBeLessThanOrEqual(390);
    const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.length}`), `axe · ${name}`).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/telefono-${name}.png` });
  };
  // La barra delle sezioni sta in fondo allo schermo, a tutta larghezza.
  const nav = await page.getByRole("navigation", { name: "Sezioni" }).boundingBox();
  expect(nav!.y + nav!.height).toBeGreaterThan(830);
  expect(nav!.width).toBeGreaterThan(380);
  // «Profilo» sta in alto, nell'intestazione, non nella barra in basso.
  await expect(page.getByRole("navigation", { name: "Sezioni" }).getByRole("button", { name: "Profilo" })).toBeHidden();
  const prof = await page.getByRole("banner").getByRole("button", { name: "Profilo", exact: true }).boundingBox();
  expect(prof!.y).toBeLessThan(80);
  expect(prof!.height).toBeGreaterThanOrEqual(44);

  await page.getByLabel("Assistita").check();
  await page.getByRole("button", { name: "Apri esempio" }).click();
  await expect(page.getByTestId("draft-0")).toBeVisible({ timeout: 20_000 });
  await check("importa");
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await page.getByLabel("Giorno").fill(DAY);
  await expect(page.getByTestId("active-blocks")).toBeVisible();
  await check("oggi");
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: /Inizia: Forza e massa/ }).click();
  await page.getByRole("button", { name: "Mi sono bloccato" }).click();
  await check("studio");
  for (const t of ["Agenda", "Materiali", "Profilo"]) {
    await page.getByRole("button", { name: t, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: t })).toBeVisible();
    await check(t.toLowerCase());
  }
  // In fondo alla pagina l'ultimo comando resta sopra la barra.
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const last = page.locator("main button").last();
  const box = await last.boundingBox();
  const bar = await page.getByRole("navigation", { name: "Sezioni" }).boundingBox();
  expect(box!.y + box!.height).toBeLessThanOrEqual(bar!.y);
});
