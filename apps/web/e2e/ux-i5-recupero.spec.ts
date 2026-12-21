import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Piano UX I5 · «Se salto un compito so come recuperarlo». Stati per compito (fatti, da fare, saltati, rinviati),
// «Ti resta …» con Ripianifica e Decido più tardi, nessuna modifica al piano prima della conferma.

const DAY = "2026-12-17"; // giovedì
const NEXT = "2026-12-18"; // venerdì

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

interface Ctx { h: Record<string, string>; pid: string; request: APIRequestContext }

async function ctx(request: APIRequestContext): Promise<Ctx> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [4, 5].map((weekday) => ({ weekday, start: "15:00", end: "17:30", kind: "AVAILABLE" })) },
  });
  return { h, pid, request };
}

async function task(c: Ctx, subject: string): Promise<string> {
  const d = await (await c.request.post("/v1/drafts", {
    headers: { ...c.h, "Idempotency-Key": key() },
    data: { fields: { kind: "STUDY", subject, title: `${subject} di oggi`, due: { kind: "NONE" } } },
  })).json();
  const r = await (await c.request.post(`/v1/drafts/${d.id}/confirm`, {
    headers: { ...c.h, "Idempotency-Key": key(), "If-Match": String(d.version) },
  })).json();
  return r.commitment.id;
}

type PlanJson = { id: string; version: number; blocks: { seq: number; type: string; label: string | null; start: string;
  end: string; state: string }[] };

async function plan(c: Ctx, day: string, items: [string, number, boolean][],
  pinned: { label: string; start: string; end: string }[] = []): Promise<PlanJson> {
  const p = await (await c.request.post(`/v1/profiles/${c.pid}/plans/${day}/proposals`, {
    headers: { ...c.h, "Idempotency-Key": key() },
    data: { items: items.map(([commitmentId, minutes, splittable]) => ({ commitmentId, minutes, splittable })),
      pinned, order: "AS_GIVEN" },
  })).json();
  return (await c.request.post(`/v1/plans/${p.id}/accept`, { headers: { ...c.h, "Idempotency-Key": key() } })).json();
}

async function mark(c: Ctx, p: PlanJson, label: string, state: "DONE" | "SKIPPED", nth = 0): Promise<PlanJson> {
  const b = p.blocks.filter((x) => x.type === "WORK" && x.label === label)[nth];
  const body = state === "DONE" ? { state, actualStart: b.start.slice(0, 5), actualEnd: b.end.slice(0, 5) } : { state };
  const r = await c.request.patch(`/v1/plans/${p.id}/blocks/${b.seq}`, {
    headers: { ...c.h, "If-Match": String(p.version) }, data: body,
  });
  expect(r.status()).toBe(200);
  return r.json();
}

async function active(c: Ctx, day = DAY): Promise<PlanJson | null> {
  return (await (await c.request.get(`/v1/profiles/${c.pid}/plans/${day}`, { headers: c.h })).json()).active;
}

async function open(page: Page, day = DAY): Promise<void> {
  await page.goto("/");
  await page.evaluate((d) => {
    sessionStorage.clear();
    localStorage.clear();
    sessionStorage.setItem("passo.today.day", d);
  }, day);
  await page.goto("/");
  await login(page);
  await expect(page.getByTestId("active")).toBeVisible();
}

const progress = (page: Page) => page.getByTestId("progress");

test("UX09 · unico blocco saltato: Ti resta, Decido più tardi, Ripianifica con cosa cambia, rifiuto e conferma",
  async ({ page, request }) => {
    const c = await ctx(request);
    const mat = await task(c, "Matematica");
    await plan(c, DAY, [[mat, 25, false]]);
    await open(page);
    await expect(page.getByRole("heading", { name: "Piano di giovedì 17 dicembre 2026" })).toBeVisible();

    await page.getByRole("button", { name: "Salta Matematica" }).click();
    await expect(page.getByRole("heading", { name: "Ti resta Matematica" })).toBeFocused();
    await expect(page.getByTestId("recover")).toContainText("Per giovedì 17 dicembre 2026");
    await expect(progress(page)).toContainText("0 di 1");
    await expect(progress(page)).toContainText("Saltati: Matematica.");
    expect(await axe(page)).toEqual([]);
    await page.screenshot({ path: `${shotsDir}/ux09-ti-resta.png`, fullPage: true });

    // «Decido più tardi»: il lavoro resta in sospeso, niente cambia.
    await page.getByRole("button", { name: "Decido più tardi" }).click();
    await expect(page.getByTestId("now-calm")).toContainText("In sospeso: Matematica.");
    await expect(page.getByText("Hai finito tutto.")).toHaveCount(0);
    expect((await active(c))!.blocks.find((b) => b.label === "Matematica")!.state).toBe("SKIPPED");

    // Ripianifica dalle 16:00: prima la proposta con cosa cambia; rifiuto = piano di prima.
    await page.getByLabel("Ripianifica dalle").fill("16:00");
    await page.getByTestId("now-calm").getByRole("button", { name: "Ripianifica" }).click();
    await expect(page.getByRole("heading", { name: "Proposta: cosa cambia" })).toBeFocused();
    await expect(page.getByTestId("changes")).toContainText("Matematica: aggiunta 16:00–16:25.");
    expect((await active(c))!.blocks.find((b) => b.label === "Matematica")!.state).toBe("SKIPPED");
    await page.screenshot({ path: `${shotsDir}/ux09-cosa-cambia.png`, fullPage: true });
    await page.getByRole("button", { name: "Rifiuta" }).click();
    await expect(page.getByTestId("now-calm")).toContainText("In sospeso: Matematica.");

    await page.getByLabel("Ripianifica dalle").fill("16:00");
    await page.getByTestId("now-calm").getByRole("button", { name: "Ripianifica" }).click();
    await page.getByRole("button", { name: "Accetta le modifiche" }).click();
    await expect(page.getByRole("button", { name: "Inizia Matematica" })).toBeVisible();
    await expect(progress(page)).toContainText("Da fare: Matematica.");
  });

test("UX09 · piano misto, compito diviso, tutto completato", async ({ page, request }) => {
  const c = await ctx(request);
  const [fis, sto, ing] = [await task(c, "Fisica"), await task(c, "Storia"), await task(c, "Inglese")];
  let p = await plan(c, DAY, [[fis, 50, true], [sto, 25, false], [ing, 25, false]]);
  expect(p.blocks.filter((b) => b.label === "Fisica")).toHaveLength(2); // diviso in due blocchi
  p = await mark(c, p, "Fisica", "DONE");
  await open(page);
  await expect(progress(page)).toContainText("0 di 3"); // metà Fisica non è un compito fatto
  p = await mark(c, p, "Fisica", "DONE", 1);
  p = await mark(c, p, "Storia", "SKIPPED");
  await page.reload();
  await expect(page.getByRole("button", { name: "Inizia Inglese" })).toBeVisible(); // c'è ancora da fare: prima quello
  await expect(progress(page)).toContainText("1 di 3");
  await expect(progress(page)).toContainText("Da fare: Inglese.");
  await expect(progress(page)).toContainText("Saltati: Storia.");
  p = await mark(c, p, "Inglese", "DONE");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Ti resta Storia" })).toBeVisible(); // «Hai finito tutto» no
  p = await mark(c, (await active(c))!, "Storia", "DONE");
  await page.reload();
  await expect(page.getByTestId("now-calm")).toContainText("Hai finito tutto.");
  await expect(progress(page)).toContainText("3 di 3");
});

test("UX09 · sessione aperta su un altro piano: Riprendi", async ({ page, request }) => {
  const c = await ctx(request);
  const [mat, sto] = [await task(c, "Matematica"), await task(c, "Storia")];
  const p = await plan(c, DAY, [[mat, 25, false]]);
  const r = await request.post("/v1/sessions", { headers: { ...c.h, "Idempotency-Key": key() },
    data: { profileId: c.pid, planId: p.id, blockSeq: p.blocks.find((b) => b.label === "Matematica")!.seq, localTime: "15:00" } });
  expect(r.status()).toBe(201);
  await plan(c, NEXT, [[sto, 25, false]]);
  await open(page, NEXT);
  await expect(page.getByTestId("other-session")).toContainText("Matematica");
  await page.getByTestId("other-session").getByRole("button", { name: "Riprendi" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Studio" })).toBeVisible();
  await expect(page.getByTestId("step")).toContainText("Apri il materiale di Matematica");
});

test("UX10 · 40 minuti di ritardo con appuntamento fisso: confronto, annulla, poi conferma", async ({ page, request }) => {
  const c = await ctx(request);
  const [mat, fis, sto] = [await task(c, "Matematica"), await task(c, "Fisica"), await task(c, "Storia")];
  const original = await plan(c, DAY, [[mat, 25, false], [fis, 25, false], [sto, 25, false]],
    [{ label: "Dentista", start: "16:30", end: "17:00" }]);
  await open(page);
  // Matematica finita alle 16:05 invece che alle 15:25: 40 minuti di ritardo.
  await page.getByRole("button", { name: "Ho finito Matematica" }).click();
  await page.getByLabel("Finito alle").fill("16:05");
  await page.getByRole("button", { name: "Conferma Matematica" }).click();
  await expect(page.getByTestId("active-blocks").getByTestId("plan-block").first()).toContainText("fatto alle 16:05");
  const before = (await active(c))!;
  await page.getByLabel("Ripianifica dalle").fill("16:05");
  await page.getByRole("button", { name: "Mostra cosa cambia" }).click();
  await expect(page.getByRole("heading", { name: "Proposta: cosa cambia" })).toBeFocused();
  const changes = page.getByTestId("changes");
  await expect(changes).toContainText("Fisica: da");
  const proposal = page.getByTestId("proposal-blocks");
  await expect(proposal).toContainText("16:30–17:00Dentista (fissato)"); // l'appuntamento non si sposta
  expect(await active(c)).toEqual(before); // nessuna modifica prima della conferma
  await page.screenshot({ path: `${shotsDir}/ux10-ritardo.png`, fullPage: true });

  await page.getByRole("button", { name: "Rifiuta" }).click();
  await expect(page.getByTestId("proposal")).toHaveCount(0);
  expect((await active(c))!.blocks).toEqual(before.blocks);

  await page.getByLabel("Ripianifica dalle").fill("16:05");
  await page.getByRole("button", { name: "Mostra cosa cambia" }).click();
  await page.getByRole("button", { name: "Accetta le modifiche" }).click();
  await expect(page.getByTestId("proposal")).toHaveCount(0);
  const after = (await active(c))!;
  expect(after.id).not.toBe(original.id);
  const dentist = after.blocks.find((b) => b.label === "Dentista");
  expect([dentist!.start, dentist!.end]).toEqual(["16:30:00", "17:00:00"]);
  expect(after.blocks.some((b) => b.type === "WORK" && b.label === "Fisica" && b.start >= "16:05:00")).toBe(true);
});
