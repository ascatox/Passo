import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Piano UX I4 · «Inizia apre il lavoro giusto». Dal blocco del piano si apre il lavoro sul libro ricavato dai dati
// confermati (pagine, esercizi). La materia da sola non sceglie un esercizio del catalogo (che ha solo Fisica).

const DAY = "2026-12-17"; // giovedì

// «Catalogo vuoto» simula la risposta con page.route: in WebKit il service worker della build la scavalcherebbe.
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

type Task = { subject: string; pages?: { from: number; to: number }; exercises?: string[] };

/** Impegni confermati e piano del giovedì accettato, nell'ordine dato. */
async function setup(request: APIRequestContext, tasks: Task[]): Promise<{ pid: string; h: Record<string, string> }> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: 4, start: "15:00", end: "17:00", kind: "AVAILABLE" }] },
  });
  const ids: string[] = [];
  for (const t of tasks) {
    const d = await (await request.post("/v1/drafts", {
      headers: { ...h, "Idempotency-Key": key() },
      data: { fields: { kind: "HOMEWORK", subject: t.subject, title: `Compiti di ${t.subject.toLowerCase()}`,
        due: { kind: "KNOWN", date: "2026-12-18" }, ...(t.pages ? { pages: t.pages } : {}),
        ...(t.exercises ? { exercises: t.exercises } : {}) } },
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
  expect((await request.post(`/v1/plans/${plan.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } })).status())
    .toBe(200);
  return { pid, h };
}

async function open(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate((day) => {
    sessionStorage.clear();
    localStorage.clear();
    sessionStorage.setItem("passo.today.day", day);
  }, DAY);
  await page.goto("/");
  await login(page);
  await expect(page.getByTestId("active")).toBeVisible();
}

const MAT: Task = { subject: "Matematica", pages: { from: 142, to: 142 }, exercises: ["31", "32"] };

test("UX07 · Matematica p. 142 es. 31 e 32 con solo Fisica nel catalogo: Inizia porta al libro", async ({ page, request }) => {
  await setup(request, [MAT]);
  await open(page);
  await page.getByRole("button", { name: "Inizia Matematica" }).click();

  const step = page.getByTestId("step");
  await expect(page.getByRole("heading", { name: "Esercizio 31" })).toBeFocused();
  await expect(step).toContainText("Apri il libro a pagina 142 e cerca l'esercizio 31.");
  await expect(step).toContainText("Passaggio 1 di 2");
  await expect(page.getByText(/Forza e massa/)).toHaveCount(0); // nessun esercizio di fisica scelto per somiglianza
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/ux07-libro.png`, fullPage: true });

  // «Mi serve aiuto»: una persona, le note, il materiale; nessun aiuto curato o indizio inventato.
  await page.getByRole("button", { name: "Mi serve aiuto" }).click();
  const chooser = page.locator("#help-chooser");
  await expect(chooser.getByRole("button")).toHaveText(["Chiedi a una persona"]);
  await page.getByRole("button", { name: "Mi serve aiuto" }).click();

  // «Fatto» sul primo passaggio non completa il compito: si passa all'esercizio 32.
  await page.getByRole("button", { name: "Fatto", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Esercizio 32" })).toBeFocused();
  await expect(step).toContainText("Ora l'esercizio 32, sempre a pagina 142.");
  await page.getByRole("button", { name: "Fatto", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Riepilogo" }).or(page.locator("#summary-title"))).toBeVisible();
});

test("UX07 · Storia senza pagine né esercizi: il materiale della materia, senza riferimenti inventati", async ({ page, request }) => {
  await setup(request, [{ subject: "Storia" }]);
  await open(page);
  await page.getByRole("button", { name: "Inizia Storia" }).click();
  await expect(page.getByRole("heading", { name: "Materiale di Storia" })).toBeFocused();
  await expect(page.getByTestId("step")).toContainText("Apri il materiale di Storia: «Compiti di storia».");
  await expect(page.getByTestId("step")).toContainText("Passaggio 1 di 1");
});

test("UX07 · catalogo vuoto: il libro si apre lo stesso; l'esercizio guidato resta una scelta", async ({ page, request }) => {
  await page.route("**/v1/study/exercises", (route) => route.fulfill({ json: [] }));
  await setup(request, [MAT]);
  await open(page);
  await page.getByRole("button", { name: "Inizia Matematica" }).click();
  await expect(page.getByRole("heading", { name: "Esercizio 31" })).toBeFocused();
  await page.getByTestId("guided-instead").click();
  await expect(page.getByRole("heading", { name: "Scegli un esercizio guidato" })).toBeFocused();
  await expect(page.getByTestId("from-plan")).toHaveText("Per il blocco «Matematica» del piano di oggi.");
  await page.getByRole("button", { name: "Torna al libro" }).click();
  await expect(page.getByRole("heading", { name: "Esercizio 31" })).toBeFocused();
});

test("UX08 · interrotto al secondo passaggio, riaperto senza rete, poi riconnesso: stesso punto, una sessione",
  async ({ page, context, request }) => {
    const { pid, h } = await setup(request, [MAT]);
    await open(page);
    await page.getByRole("button", { name: "Inizia Matematica" }).click();
    await page.getByRole("button", { name: "Fatto", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Esercizio 32" })).toBeFocused();
    await page.getByRole("button", { name: "Pausa" }).click();
    await expect(page.getByTestId("paused")).toBeVisible();

    // Senza rete: si esce da Studio e si rientra. Sessione e passaggi vengono dal dispositivo.
    await context.setOffline(true);
    await page.getByRole("button", { name: "Agenda", exact: true }).click();
    await page.getByRole("button", { name: "Studio", exact: true }).click();
    await expect(page.getByTestId("offline")).toBeVisible();
    await expect(page.getByTestId("resume-point")).toHaveText("Riprenderai da: passaggio 2 di 2 · Esercizio 32.");
    await page.getByRole("button", { name: "Riprendi" }).click();
    await expect(page.getByRole("heading", { name: "Esercizio 32" })).toBeFocused();
    await expect(page.getByTestId("step")).toContainText("Ora l'esercizio 32, sempre a pagina 142.");
    await page.screenshot({ path: `${shotsDir}/ux08-offline.png`, fullPage: true });

    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect(page.getByTestId("offline")).toHaveCount(0);
    await expect.poll(async () => {
      const open = await (await request.get(`/v1/profiles/${pid}/sessions?open=true`, { headers: h })).json();
      return open.map((s: { state: string; stepsDone: string[]; currentStepId: string }) =>
        [s.state, s.stepsDone.join(","), s.currentStepId]);
    }).toEqual([["ACTIVE", "es-1", "es-2"]]); // una sola sessione, nessun avanzamento perso
  });
