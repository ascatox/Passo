import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Piano UX I3 · «Posso accettare un piano senza compilare un modulo». Il piano pronto arriva da un'anteprima che non
// salva nulla; l'accettazione resta esplicita; «Modifica» apre le scelte di I1.

const DAY = "2026-12-17"; // giovedì
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
const SUBJECTS = ["Matematica", "Fisica", "Storia", "Inglese", "Scienze"];

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

/** Piani salvati della famiglia di prova, letti dal database locale (proposte, attivi, rifiutati, superati). */
function plans(): Record<string, number> {
  const db = process.env.PASSO_E2E_DB_URL ?? "postgresql://postgres:postgres@localhost:54322/postgres";
  const out = execFileSync("uv", ["run", "--quiet", "python", "-c", `
import json, psycopg, sys
with psycopg.connect(sys.argv[1]) as c:
    rows = c.execute("SELECT p.status, count(*) FROM app.plan p JOIN app.household h ON h.id = p.household_id WHERE h.slug = 'fam-1' GROUP BY p.status").fetchall()
print(json.dumps({s: n for s, n in rows}))`, db], { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"] });
  return JSON.parse(out.toString().trim().split("\n").pop()!);
}

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function setup(request: APIRequestContext, end: string | null, subjects = SUBJECTS): Promise<void> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  const slots = end ? [{ weekday: 4, start: "15:00", end, kind: "AVAILABLE" }] : [];
  const put = await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) }, data: { slots },
  });
  expect(put.status()).toBe(200);
  for (const subject of subjects) {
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

async function open(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate((day) => {
    sessionStorage.clear();
    localStorage.clear();
    sessionStorage.setItem("passo.today.day", day); // il giorno della prova, come scelto con «Giorno»
  }, DAY);
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible();
}

const card = (page: Page) => page.getByTestId("today-state");
const accept = (page: Page) => page.getByRole("button", { name: "Accetta il piano" });

for (const [w, h] of [[810, 1080], [1080, 810], [390, 844]] as const) {
  test(`UX05 · cinque compiti, «Accetta il piano» intero e libero senza scorrere a ${w}×${h}`, async ({ browser, request }) => {
    await setup(request, "19:00");
    const context = await browser.newContext({ viewport: { width: w, height: h } });
    const page = await context.newPage();
    const preview = page.waitForResponse((r) => r.url().endsWith(`/plans/${DAY}/preview`) && r.status() === 200);
    await open(page);
    await expect(card(page)).toHaveAttribute("data-state", "plan");
    await expect(accept(page)).toBeEnabled();

    // Il riepilogo corrisponde ai blocchi restituiti: primo compito, durata con pause, ora di fine.
    const p = await (await preview).json();
    const work = p.blocks.filter((b: { type: string }) => b.type === "WORK");
    const last = work[work.length - 1];
    const minutes = p.blocks.filter((b: { type: string; end: string }) =>
      (b.type === "WORK" || b.type === "BREAK") && b.end <= last.end).reduce((n: number, b: { minutes: number }) => n + b.minutes, 0);
    expect(minutes).toBeGreaterThan(5 * 25);
    await expect(card(page).getByRole("heading")).toHaveText(`Si parte con ${work[0].label}`);
    await expect(page.getByTestId("plan-summary")).toContainText("5 compiti");
    await expect(page.getByTestId("plan-summary")).toContainText(`alle ${last.end.slice(0, 5)}`);

    // Rettangolo del pulsante: intero nella finestra, senza scorrere, e nessun altro elemento sopra.
    const fit = await accept(page).evaluate((el) => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return { scrollY: window.scrollY, top: r.top, left: r.left, bottom: r.bottom, right: r.right,
        vw: window.innerWidth, vh: window.innerHeight, free: top === el || el.contains(top),
        wide: document.documentElement.scrollWidth > window.innerWidth,
        clipped: [...document.querySelectorAll("[data-testid=today-state] *")].some((n) => n.scrollWidth > n.clientWidth + 1) };
    });
    expect(fit.scrollY).toBe(0);
    expect(fit.top).toBeGreaterThanOrEqual(0);
    expect(fit.left).toBeGreaterThanOrEqual(0);
    expect(fit.bottom).toBeLessThanOrEqual(fit.vh);
    expect(fit.right).toBeLessThanOrEqual(fit.vw);
    expect(fit.free).toBe(true); // la barra di navigazione non lo copre
    expect(fit.wide).toBe(false); // niente scorrimento orizzontale
    expect(fit.clipped).toBe(false); // nessun testo della scheda tagliato
    expect(await axe(page)).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/ux05-${w}x${h}.png` });
    expect(plans()).toEqual({}); // l'anteprima non ha salvato nulla
    await context.close();
  });
}

test("UX06 · tempo assente e insufficiente, modifica, rifiuto, riapertura, doppio clic", async ({ page, request }) => {
  await setup(request, null, ["Matematica", "Fisica", "Storia"]);
  await open(page);

  // Nessun tempo per il giorno: lo si imposta da qui e si torna al piano.
  await expect(card(page)).toHaveAttribute("data-state", "no-time");
  await page.getByRole("button", { name: "Imposta il tempo di oggi" }).click();
  await expect(page.getByLabel("Dalle", { exact: true })).toBeFocused();
  await page.getByLabel("Dalle", { exact: true }).fill("15:00");
  await page.getByLabel("Alle", { exact: true }).fill("16:30");
  await page.getByRole("button", { name: "Salva e torna al piano" }).click();

  // Tempo insufficiente: cosa resta fuori si vede prima di accettare.
  await expect(card(page)).toHaveAttribute("data-state", "plan");
  await expect(page.getByTestId("plan-left-out")).toContainText("Resta fuori oggi:");
  await expect(page.getByTestId("plan-left-out")).toContainText("Storia");
  await page.screenshot({ path: `${shotsDir}/ux06-resta-fuori.png`, fullPage: true });

  // Modifica: tolgo Storia e torno al piano pronto, che ora ci sta.
  await page.getByRole("button", { name: "Modifica", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Prepara il piano" })).toBeFocused();
  await page.getByTestId("candidate").filter({ hasText: "Storia" }).getByRole("checkbox").first().uncheck();
  await page.getByTestId("plan-back").click();
  await expect(card(page)).toHaveAttribute("data-state", "plan");
  await expect(page.getByTestId("plan-left-out")).toHaveCount(0);
  await expect(page.getByTestId("plan-summary")).toContainText("2 compiti");

  // Riapertura: nessuna proposta salvata solo per aver guardato.
  await page.getByRole("button", { name: "Agenda", exact: true }).click();
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.getByTestId("plan-summary")).toContainText("2 compiti");
  expect(plans()).toEqual({});

  // Rifiuto di una proposta dettagliata: si torna alle scelte, nessun piano attivo.
  await page.getByRole("button", { name: "Modifica", exact: true }).click();
  await page.getByRole("button", { name: "Proponi il piano" }).click();
  await page.getByRole("button", { name: "Rifiuta" }).click();
  await expect(page.getByTestId("plan-form")).toBeVisible();
  await expect(page.getByTestId("active")).toHaveCount(0);
  await page.getByTestId("plan-back").click();

  // Doppio clic su «Accetta il piano»: un solo piano attivo, nessuna proposta in sospeso.
  await expect(accept(page)).toBeEnabled();
  await accept(page).dblclick();
  await expect(page.getByRole("heading", { name: "Piano di oggi" })).toBeFocused();
  await expect(page.getByRole("button", { name: /^Inizia/ })).toBeVisible(); // dopo l'accettazione: Inizia
  expect(plans()).toEqual({ ACTIVE: 1, REJECTED: 1 });
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/ux06-accettato.png`, fullPage: true });

  // Un compito nuovo non sostituisce il piano attivo.
  await setup(request, "16:00", ["Scienze"]);
  await page.getByRole("button", { name: "Agenda", exact: true }).click();
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.getByTestId("active")).toBeVisible();
  await expect(card(page)).toHaveCount(0);
  expect(plans()).toEqual({ ACTIVE: 1, REJECTED: 1 });
});
