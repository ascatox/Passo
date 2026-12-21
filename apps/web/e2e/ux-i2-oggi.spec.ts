import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Piano UX I2 · Oggi distingue tre situazioni reali (nessun compito, solo bozze, compiti confermati) e un
// caricamento o un errore non sembrano mai un'agenda vuota. UX04: dal primo accesso al campo in un tocco.

// Il service worker della build serve le richieste senza passare da page.route in WebKit (come B25 in fase7):
// queste prove simulano risposte e errori di rete, quindi lo si esclude.
test.use({ serviceWorkers: "block" });

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function firstOpen(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => {
    sessionStorage.clear();
    localStorage.clear();
  });
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible();
}

async function draft(request: APIRequestContext, subject: string): Promise<{ id: string; version: number }> {
  const h = await token(request);
  return (await request.post("/v1/drafts", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { fields: { kind: "STUDY", subject, title: `${subject} di oggi`, due: { kind: "NONE" } } },
  })).json();
}

const state = (page: Page) => page.getByTestId("today-state");

test("UX04 · primo accesso: Oggi senza compiti, un tocco e il campo è pronto", async ({ page }) => {
  await firstOpen(page);
  await expect(state(page)).toHaveAttribute("data-state", "empty");
  await expect(state(page)).toContainText("Ancora nessun compito.");
  await expect(page.getByTestId("plan-form")).toHaveCount(0); // nessun modulo vuoto da compilare
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/ux04-oggi-vuoto.png`, fullPage: true });

  await page.getByTestId("start-add").click(); // l'unico tocco
  const dialog = page.getByRole("dialog", { name: "Aggiungi" });
  await expect(dialog.getByLabel("Cosa devi fare per scuola?")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("start-add")).toBeFocused(); // il focus torna da dove si era partiti
});

test("I2 · solo bozze: Controlla le bozze con il numero; poi compiti confermati: il piano", async ({ page, request }) => {
  const a = await draft(request, "Fisica");
  await draft(request, "Storia");
  await firstOpen(page);
  await expect(state(page)).toHaveAttribute("data-state", "drafts");
  await expect(state(page)).toContainText("2 bozze aspettano che le controlli.");
  await page.screenshot({ path: `${shotsDir}/ux-i2-bozze.png`, fullPage: true });
  await page.getByRole("button", { name: "Controlla le bozze (2)" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Agenda" })).toBeVisible();

  const h = await token(request);
  const r = await request.post(`/v1/drafts/${a.id}/confirm`, {
    headers: { ...h, "Idempotency-Key": key(), "If-Match": String(a.version) },
  });
  expect(r.status()).toBe(200);
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  // Compiti confermati: si va al piano (I3). Oggi non c'è tempo disponibile, quindi lo si imposta da qui.
  await expect(state(page)).toHaveAttribute("data-state", "no-time");
  await expect(page.getByRole("button", { name: "Imposta il tempo di oggi" })).toBeVisible();
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/ux-i2-compiti.png`, fullPage: true });
});

test("I2 · un errore di caricamento non sembra un'agenda vuota", async ({ page }) => {
  await firstOpen(page);
  await page.route("**/v1/profiles/*/plans/*", (route) => route.abort("internetdisconnected"));
  await page.getByRole("button", { name: "Agenda", exact: true }).click();
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Non riesco a raggiungere Passo. Riprova tra poco.");
  await expect(state(page)).toHaveCount(0);
  await expect(page.getByText("Ancora nessun compito.")).toHaveCount(0);
  await page.unroute("**/v1/profiles/*/plans/*");
  await page.getByTestId("today-retry").click();
  await expect(state(page)).toHaveAttribute("data-state", "empty");
  await expect(page.getByRole("alert")).toHaveCount(0);
});
