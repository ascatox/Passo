import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { login, resetHousehold, setFault, setStt, shotsDir, token } from "./helpers";

// CR-004 O2 · materiale e punti attesi. OR04: due pagine su quattro, nessun punto dalle altre. OR05: senza fonte si
// riascolta soltanto, con la frase della CR e nessun giudizio. OR06: escludere un punto o cambiare la fonte chiede di
// confermare di nuovo il perimetro. Ingresso da Oggi con «Ripeti», scaletta chiusa mentre si parla, tre formati.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIAL = path.resolve(HERE, "..", "..", "..", "synthetic", "materials", "repubblica-augusto.pdf");
const SHOTS = process.env.PASSO_SHOTS_DIR ?? shotsDir;
const ASK = "Aggiungi il materiale per confrontare la tua spiegazione";
const LABEL = /Dalla Repubblica ad Augusto/;
const OTHER_PAGES = /pretorian|Ara Pacis|Tiberio|esercito permanente/;
const SAID = "Nel 31 avanti Cristo Ottaviano vinse ad Azio contro Antonio e Cleopatra.";

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function upload(request: APIRequestContext): Promise<{ id: string; h: Record<string, string> }> {
  const h = await token(request);
  const data = readFileSync(MATERIAL);
  const ticket = await (await request.post("/v1/sources/uploads", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { mime: "application/pdf", size: data.length, sha256: createHash("sha256").update(data).digest("hex") },
  })).json();
  expect((await request.put(ticket.uploadUrl, { data })).status()).toBe(204);
  expect((await request.post(`/v1/sources/${ticket.source.id}/complete`, { headers: h })).ok()).toBe(true);
  return { id: ticket.source.id, h };
}

async function study(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
}

async function choose(page: Page, subject = "Storia"): Promise<void> {
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill(subject);
  await page.getByRole("textbox", { name: "Argomento (facoltativo)" }).fill("Augusto");
  await page.getByRole("button", { name: "Avanti" }).click();
  await expect(page.getByTestId("oral-ready")).toBeVisible();
}

/** Sceglie le pagine della scheda sintetica. */
async function pick(page: Page, pages: number[]): Promise<void> {
  const box = page.getByTestId("oral-material");
  await box.getByRole("checkbox", { name: LABEL }).check();
  for (const n of [1, 2, 3, 4]) {
    await box.getByRole("checkbox", { name: `Pagina ${n}`, exact: true }).setChecked(pages.includes(n));
  }
  await box.getByRole("button", { name: "Usa questo materiale" }).click();
}

async function check(page: Page, name: string): Promise<void> {
  const { width } = page.viewportSize()!;
  expect(await page.evaluate(() => document.documentElement.scrollWidth), `larghezza · ${name}`).toBeLessThanOrEqual(width);
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`), `axe · ${name}`).toEqual([]);
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

/** Testo a mano e conferma: il percorso senza microfono, che vale in ogni browser. */
async function answer(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill(SAID);
  await expect(page.getByTestId("oral-grid")).toHaveCount(0); // mentre si espone la scaletta non c'è
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-done")).toBeVisible();
}

test("OR04 · due pagine su quattro: ogni punto rimanda a una delle due; si corregge e si conferma", async ({ page, request }) => {
  await upload(request);
  await study(page);
  await choose(page);
  await expect(page.getByTestId("oral-chosen")).toContainText(ASK); // nessun legame: niente scelto da solo
  await page.getByRole("button", { name: "Scegli il materiale" }).click();
  await expect(page.getByRole("heading", { name: "Con che cosa confronti?" })).toBeFocused();
  await pick(page, [1, 2]);
  await expect(page.getByTestId("oral-chosen")).toContainText("pagine 1, 2");

  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  const grid = page.getByTestId("oral-grid");
  await expect(page.getByRole("heading", { name: "Punti attesi" })).toBeFocused();
  const concepts = page.getByTestId("oral-concept");
  await expect(concepts).toHaveCount(4);
  await expect(grid).not.toContainText(OTHER_PAGES);
  for (const c of await concepts.all()) {
    await expect(c.locator("blockquote").first()).toBeVisible();
    await expect(c).toContainText(/pagina [12](?!\d)/);
  }

  await concepts.first().getByRole("button", { name: /Apri la pagina/ }).click();
  await expect(page.getByTestId("viewer").locator("mark")).toContainText("triumvirato");
  await page.getByRole("button", { name: "Chiudi la pagina" }).click();

  await concepts.nth(1).getByRole("button", { name: /^Escludi/ }).click();
  await expect(concepts.nth(1)).toContainText("Escluso");
  await concepts.nth(0).getByRole("button", { name: /^Modifica «/ }).click();
  await page.getByRole("textbox", { name: "Titolo", exact: true }).fill("Il secondo triumvirato del 43");
  await page.getByRole("button", { name: "Salva" }).click();
  await expect(concepts.nth(0)).toContainText("modificato da te");

  await page.getByRole("button", { name: "Aggiungi un punto" }).click();
  await page.getByRole("combobox", { name: "Da quale pagina?" }).selectOption({ index: 1 });
  await page.getByRole("radio", { name: /La vittoria aprì la strada/ }).check();
  await page.getByRole("textbox", { name: "Titolo (facoltativo)" }).fill("Il predominio di Ottaviano");
  await page.getByRole("button", { name: "Aggiungi questa frase" }).click();
  await expect(concepts).toHaveCount(5);
  await expect(concepts.last()).toContainText("aggiunto da te");

  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toContainText("parte dopo che hai confermato il tuo testo");
  await expect(page.getByRole("button", { name: /confronta/i })).toHaveCount(0); // niente pulsanti morti
  await page.getByRole("button", { name: "Torna indietro" }).click();
  await expect(page.getByTestId("oral-ready")).toBeVisible();
  await expect(grid).toHaveCount(0);
});

test("OR04 · mentre si parla la scaletta è chiusa e non si può aprire", async ({ page, request, browserName }) => {
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium");
  await page.context().grantPermissions(["microphone"]);
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext();
      const out = ctx.createMediaStreamDestination();
      const tone = ctx.createOscillator();
      tone.connect(out);
      tone.start();
      return out.stream;
    };
  });
  await upload(request);
  await study(page);
  await choose(page);
  await page.getByRole("button", { name: "Scegli il materiale" }).click();
  await pick(page, [1, 2]);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeVisible();
  await expect(page.getByTestId("oral-grid")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /punti attesi|materiale/i })).toHaveCount(0);
  await expect(page.getByTestId("oral")).not.toContainText("triumvirato");
  await page.getByRole("button", { name: "Pausa" }).click();
  await expect(page.getByRole("button", { name: /punti attesi|materiale/i })).toHaveCount(0);
});

test("OR05 · solo riascolto: la frase della CR, nessun giudizio", async ({ page }) => {
  await study(page);
  await choose(page);
  await expect(page.getByTestId("oral-chosen")).toContainText(ASK);
  await answer(page);
  const points = page.getByTestId("oral-points");
  await expect(points.getByRole("status")).toHaveText(ASK);
  await expect(page.getByRole("button", { name: "Controlla i punti attesi" })).toHaveCount(0);
  await expect(points).not.toContainText(/corrett|sbagliat|errore|voto|punteggio/i);

  // Si può aggiungere il materiale anche dopo: appunti incollati.
  await points.getByRole("button", { name: "Aggiungi il materiale" }).click();
  await page.getByRole("textbox", { name: "Oppure incolla i tuoi appunti" })
    .fill("Nel 31 a.C. ad Azio Ottaviano sconfisse Antonio. Nel 27 a.C. il Senato gli diede il titolo di Augusto.");
  await page.getByRole("button", { name: "Usa questo materiale" }).click();
  await expect(page.getByTestId("oral-grid")).toContainText("Appunti incollati");
  await expect(page.getByTestId("oral-concept").first()).toBeVisible();
});

test("OR06 · escludere un punto e cambiare la fonte chiedono una nuova conferma", async ({ page, request }) => {
  const { id, h } = await upload(request);
  await study(page);
  await choose(page);
  await page.getByRole("button", { name: "Scegli il materiale" }).click();
  await pick(page, [1, 2]);
  await answer(page);
  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toBeVisible();

  await page.getByTestId("oral-concept").nth(2).getByRole("button", { name: /^Escludi/ }).click();
  await expect(page.getByTestId("oral-grid")).toContainText("conferma di nuovo i punti");
  await expect(page.getByTestId("oral-confirmed")).toHaveCount(0);
  await page.getByRole("button", { name: "Torna indietro" }).click();
  await expect(page.getByTestId("oral-points")).toContainText("conferma");
  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toBeVisible();

  // La fonte se ne va e ne arriva una nuova versione.
  expect((await request.delete(`/v1/sources/${id}`, { headers: h })).status()).toBe(204);
  await upload(request);
  await page.getByRole("button", { name: "Torna indietro" }).click();
  await page.getByRole("button", { name: "Voglio correggere la mia risposta" }).click();
  await page.getByRole("button", { name: "Indietro" }).click(); // rilegge la prova
  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  const grid = page.getByTestId("oral-grid");
  await expect(grid).toHaveAttribute("data-state", "STALE");
  await expect(grid).toContainText("Scegli di nuovo le pagine");
  await expect(grid).not.toContainText("formarono il secondo triumvirato");
  await expect(page.getByRole("button", { name: "Confermo questi punti" })).toHaveCount(0);
  await grid.getByRole("button", { name: "Scegli il materiale" }).click();
  await pick(page, [1, 2]);
  await expect(page.getByTestId("oral-concept")).toHaveCount(4);
  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toBeVisible();
});

/** Un piano di oggi accettato, con una verifica di Storia sulle pagine 1 e 2. */
async function todayPlan(request: APIRequestContext): Promise<void> {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome" }).format(new Date());
  const weekday = new Date(`${day}T12:00:00Z`).getUTCDay() || 7;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday, start: "15:00", end: "17:00", kind: "AVAILABLE" }] },
  });
  const due = new Date(Date.parse(`${day}T12:00:00Z`) + 3 * 86_400_000).toISOString().slice(0, 10);
  const d = await (await request.post("/v1/drafts", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { fields: { kind: "EXAM", subject: "Storia", title: "Augusto", due: { kind: "KNOWN", date: due },
      pages: { from: 1, to: 2 } } },
  })).json();
  const c = await (await request.post(`/v1/drafts/${d.id}/confirm`, {
    headers: { ...h, "Idempotency-Key": key(), "If-Match": String(d.version) },
  })).json();
  const plan = await (await request.post(`/v1/profiles/${pid}/plans/${day}/proposals`, {
    headers: { ...h, "Idempotency-Key": key() },
    data: { items: [{ commitmentId: c.commitment.id, minutes: 25, splittable: false }], order: "AS_GIVEN" },
  })).json();
  expect((await request.post(`/v1/plans/${plan.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } })).status())
    .toBe(200);
}

const planOf = async (request: APIRequestContext): Promise<string> => {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome" }).format(new Date());
  return JSON.stringify((await (await request.get(`/v1/profiles/${pid}/plans/${day}`, { headers: h })).json()).active);
};

test("Da Oggi: «Ripeti» è secondario, porta materia, argomento e pagine del compito; il piano non cambia", async ({ page, request }) => {
  await upload(request);
  await todayPlan(request);
  const before = await planOf(request);
  await study(page);
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.locator(".now-start")).toHaveText(/Inizia/);
  const repeat = page.getByRole("button", { name: /^Ripeti ad alta voce/ });
  await expect(repeat).toHaveCount(1);
  await expect(repeat).not.toHaveClass(/primary|now-start/);
  await page.screenshot({ path: `${SHOTS}/oggi-ripeti.png`, fullPage: true });
  await repeat.click();
  await expect(page.getByTestId("oral-ready")).toBeVisible();
  await expect(page.getByTestId("oral-about")).toContainText("Storia · Augusto · blocco");
  await expect(page.getByTestId("oral-chosen")).toContainText("pagine 1, 2");
  await expect(page.getByRole("button", { name: "Inizia a ripetere" })).toBeVisible();
  await page.getByRole("button", { name: "Cambia materiale o pagine" }).click();
  await expect(page.getByTestId("oral-material").getByRole("checkbox", { name: "Pagina 2" })).toBeChecked();
  await page.getByRole("button", { name: "Indietro" }).click();
  await answer(page);
  expect(await planOf(request)).toBe(before);
});

test.describe("aspetto", () => {
  test.use({ deviceScaleFactor: 2 });

  const LAYOUTS = [
    { name: "ipad-verticale", width: 810, height: 1080, theme: "light" },
    { name: "ipad-orizzontale", width: 1080, height: 810, theme: "dark" },
    { name: "telefono", width: 390, height: 844, theme: "light" },
    { name: "telefono-scuro", width: 390, height: 844, theme: "dark" },
  ] as const;

  for (const l of LAYOUTS) {
    test(`axe e nessuno scorrimento orizzontale · ${l.name} ${l.theme}`, async ({ page, request }) => {
      test.setTimeout(90_000);
      mkdirSync(SHOTS, { recursive: true });
      await page.setViewportSize({ width: l.width, height: l.height });
      await page.emulateMedia({ colorScheme: l.theme });
      await upload(request);
      await todayPlan(request);
      await study(page);
      const shot = (n: string) => check(page, `${l.name}-${n}`);
      await page.getByRole("button", { name: "Oggi", exact: true }).click();
      await expect(page.getByRole("button", { name: /^Ripeti ad alta voce/ })).toBeVisible();
      await shot("01-oggi");
      await page.getByRole("button", { name: /^Ripeti ad alta voce/ }).click();
      await expect(page.getByTestId("oral-chosen")).toContainText("pagine 1, 2");
      await shot("02-pronto");
      await page.getByRole("button", { name: "Cambia materiale o pagine" }).click();
      await expect(page.getByTestId("oral-material")).toBeVisible();
      await shot("03-materiale");
      await page.getByRole("button", { name: "Indietro" }).click();
      await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
      await expect(page.getByTestId("oral-concept")).toHaveCount(4);
      await shot("04-punti");
      await page.getByTestId("oral-concept").nth(1).getByRole("button", { name: /^Escludi/ }).click();
      await expect(page.getByTestId("oral-concept").nth(1)).toContainText("Escluso");
      await page.getByTestId("oral-concept").nth(0).getByRole("button", { name: /^Modifica «/ }).click();
      await page.getByRole("button", { name: "Aggiungi un punto" }).click();
      await expect(page.getByRole("radio").first()).toBeVisible();
      await shot("05-punti-modifica");
      await page.getByRole("button", { name: "Annulla" }).click();
      await page.getByRole("button", { name: "Confermo questi punti" }).click();
      await expect(page.getByTestId("oral-confirmed")).toBeVisible();
      await shot("06-confermati");
      await page.getByRole("button", { name: "Torna indietro" }).click();
      await answer(page);
      await shot("07-dopo-la-risposta");
    });
  }
});
