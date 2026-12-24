import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page, type APIRequestContext } from "@playwright/test";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { login, resetHousehold, setFault, setStt, shotsDir, token } from "./helpers";

// CR-004 O1 · «Ripeti con Passo», ascolto libero. OR01: 20 secondi di silenzio non chiudono il turno e il testo si
// riascolta e si corregge. OR02: microfono negato (testo a mano) e motore fermo (riascolto, poi nuovo tentativo).
// OR03: pausa, ripresa, scarto, microfono spento, nessuna copia. La trascrizione è in REPLAY, tranne l'ultima prova
// (PASSO_E2E_STT_LOCAL=1 con passo-stt in LOCAL). Il microfono finto esiste solo in Chromium.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VOICE = path.resolve(HERE, "..", "..", "..", "synthetic", "oral", "due-frasi-20s-silenzio.wav");
const SHOTS = process.env.PASSO_SHOTS_DIR ?? shotsDir;
const LOCAL = process.env.PASSO_E2E_STT_LOCAL === "1";

const test = base.extend({
  launchOptions: [async ({ browserName, launchOptions }, use) => {
    await use(browserName !== "chromium" ? launchOptions : {
      ...launchOptions,
      args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${VOICE}`],
    });
  }, { scope: "worker" }],
});

const HEARD = "Nel 43 avanti Cristo Antonio, Lepido e Ottaviano si unirono nel secondo triumvirato. "
  + "Nel 31 avanti Cristo Ottaviano non perse contro Antonio e Cleopatra ad Asio.";
const SCENARIO = { default: { text: HEARD, uncertain: ["Asio"], durationMs: 30_000 } };

const needsMic = (browserName: string) =>
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium (WebKit non ne ha uno)");

test.beforeEach(async ({ page, request }) => {
  setFault(null);
  setStt(SCENARIO);
  resetHousehold("fam-1", true);
  if (!LOCAL) await engine(request, "REPLAY");
  // Si contano le richieste di microfono e si tengono le tracce, per vedere che si spengono davvero.
  await page.addInitScript(() => {
    const w = window as unknown as { tracks: MediaStreamTrack[] };
    w.tracks = [];
    const media = navigator.mediaDevices;
    if (!media?.getUserMedia) return;
    const real = media.getUserMedia.bind(media);
    media.getUserMedia = async (c) => {
      const stream = await real(c);
      w.tracks.push(...stream.getTracks());
      return stream;
    };
  });
});
test.afterAll(() => setStt(null));

/** Il testo com'è scritto, senza le etichette lette dalla voce («nome», «data»…). */
const said = (page: Page) => page.getByTestId("oral-text").evaluateAll((all) => all.map((el) => {
  const copy = el.cloneNode(true) as HTMLElement;
  copy.querySelectorAll(".sr-only").forEach((x) => x.remove());
  return copy.textContent;
}).join(" | "));
const reads = (page: Page, text: string | RegExp, timeout = 15_000) => {
  const poll = expect.poll(() => said(page), { timeout });
  return typeof text === "string" ? poll.toContain(text) : poll.toMatch(text);
};

const tracks = (page: Page) => page.evaluate(() =>
  (window as unknown as { tracks: MediaStreamTrack[] }).tracks.map((t) => t.readyState));

/** Il microfono non si apre: lo stesso errore che dà il browser quando il permesso è negato. */
const deny = (page: Page) => page.addInitScript(() => {
  if (!navigator.mediaDevices) return;
  navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("no", "NotAllowedError"));
});

async function study(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
}

async function ready(page: Page, topic = "Augusto"): Promise<void> {
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
  await page.getByRole("textbox", { name: "Argomento (facoltativo)" }).fill(topic);
  await page.getByRole("button", { name: "Avanti" }).click();
  await expect(page.getByTestId("oral-ready")).toBeVisible();
}

const config = async (request: APIRequestContext) =>
  (await (await request.get("/v1/oral/config", { headers: await token(request) })).json()).stt as string;
/** Il core ricorda per 10 secondi se il motore è pronto. */
const engine = (request: APIRequestContext, stt: string) =>
  expect.poll(() => config(request), { timeout: 20_000, intervals: [1000] }).toBe(stt);

async function openSessions(request: APIRequestContext): Promise<unknown[]> {
  const h = await token(request);
  const pid = (await (await request.get("/v1/me", { headers: h })).json()).profiles[0].id;
  return (await request.get(`/v1/profiles/${pid}/oral`, { headers: h })).json();
}

/** Secondi veri dentro la registrazione, decodificando il blob del lettore. */
const audioSeconds = (page: Page) => page.evaluate(async () => {
  const ctx = new AudioContext();
  const out: number[] = [];
  for (const a of document.querySelectorAll("audio")) {
    out.push((await ctx.decodeAudioData(await (await fetch(a.src)).arrayBuffer())).duration);
  }
  await ctx.close();
  return out;
});

/** Tutto ciò che il browser conserva: nessun testo né audio della prova. */
const stored = (page: Page) => page.evaluate(async () => {
  const out: string[] = [JSON.stringify(localStorage), JSON.stringify(sessionStorage)];
  for (const { name } of await indexedDB.databases()) {
    const db = await new Promise<IDBDatabase>((ok) => { const r = indexedDB.open(name!); r.onsuccess = () => ok(r.result); });
    for (const store of Array.from(db.objectStoreNames)) {
      const all = await new Promise<unknown[]>((ok) => {
        const r = db.transaction(store).objectStore(store).getAll();
        r.onsuccess = () => ok(r.result);
      });
      out.push(JSON.stringify(all.map((v) => (v instanceof Blob ? `BLOB ${v.type}` : v))));
    }
    db.close();
  }
  return out.join("\n");
});

test("OR01 · 20 secondi di silenzio non chiudono nulla; si riascolta, si corregge, si conferma", async ({ page, request, browserName }) => {
  needsMic(browserName);
  test.setTimeout(90_000);
  const sent: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/v1/oral/") && r.method() !== "GET") sent.push(r.method()); });
  await study(page);
  await ready(page);
  await expect(page.getByTestId("oral-destination")).toContainText("L'audio parte solo quando premi «Ho finito»");
  await expect(page.getByTestId("oral-replay")).toHaveText("Trascrizione di prova");
  expect(await tracks(page)).toEqual([]); // nessun microfono prima del gesto

  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeFocused();
  await expect(page.getByTestId("oral-time")).toHaveCount(0); // il tempo è nascosto
  await page.waitForTimeout(34_000); // la traccia ha le due frasi e, in mezzo, 20 secondi di silenzio
  await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Pausa" })).toBeVisible();
  await page.getByRole("button", { name: "Mostra il tempo" }).click();
  await expect(page.getByTestId("oral-time")).toContainText("0:3");
  expect(sent).toEqual([]); // niente è partito

  await page.getByRole("button", { name: "Ho finito" }).click();
  await reads(page, "Cleopatra ad Asio");
  expect(await tracks(page)).toEqual(["ended"]);
  const [seconds] = await audioSeconds(page);
  expect(seconds).toBeGreaterThan(30);
  await expect(page.getByLabel("Riascolta la parte 1")).toBeVisible();
  await page.getByRole("button", { name: "Riascolta il punto «Asio»" }).click();
  await expect.poll(() => page.locator("audio").evaluate((a: HTMLAudioElement) => !a.paused)).toBe(true);
  await expect(page.locator("mark.uncertain")).toHaveText("[incerto, nome] Asio");
  await expect(page.locator("mark.negation")).toHaveText("[negazione] non");
  await expect(page.locator("mark.date").first()).toHaveText("[data] 43 avanti Cristo");

  await page.getByRole("button", { name: /Il microfono ha capito male/ }).click();
  const box = page.getByRole("textbox", { name: "Testo della parte 1" });
  await box.fill(HEARD.replace("Asio", "Azio"));
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByRole("heading", { name: "Testo confermato" })).toBeFocused();
  await expect(page.getByTestId("oral-turn")).toContainText("Cleopatra ad Azio");
  await expect(page.locator("audio")).toHaveCount(0); // l'audio si butta alla conferma
  expect(await stored(page)).not.toContain("triumvirato");

  await expect(page.getByRole("checkbox", { name: "Conserva il testo per 30 giorni" })).not.toBeChecked();
  await page.getByRole("button", { name: "Chiudi", exact: true }).click();
  await expect(page.getByRole("button", { name: "Apri «Ripeti con Passo»" })).toBeFocused();
  expect(JSON.stringify(await openSessions(request))).not.toContain("triumvirato");
});

test("OR02 · microfono negato: testo a mano, conferma, correzione della risposta", async ({ page }) => {
  await deny(page);
  await study(page);
  await ready(page);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByTestId("oral-manual")).toContainText(/Il microfono non è permesso|non riesce a registrare/);
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill("Ad Azio vinse Ottaviano.");
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await reads(page, "Ad Azio vinse Ottaviano.");
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-done")).toBeVisible();

  // Rettifica del testo e nuova risposta sono due cose diverse.
  await page.getByRole("button", { name: "Voglio correggere la mia risposta" }).click();
  await page.getByRole("button", { name: "Indietro" }).click();
  // Ripensarci, o scartare la correzione, lascia la risposta già confermata.
  await page.getByRole("button", { name: "Voglio correggere la mia risposta" }).click();
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await page.getByRole("button", { name: "Scarta" }).click();
  await expect(page.getByTestId("oral-turn")).toHaveCount(1);
  await page.getByRole("button", { name: "Voglio correggere la mia risposta" }).click();
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill("Anzi, la battaglia fu nel 31 avanti Cristo.");
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-turn")).toHaveCount(2);
  await expect(page.getByTestId("oral-turn").nth(1)).toContainText("Correzione della risposta");
  await page.getByRole("checkbox", { name: "Conserva il testo per 30 giorni" }).check();
  await page.getByRole("button", { name: "Ricomincia" }).click();
  await expect(page.getByRole("heading", { name: "Cosa vuoi ripetere?" })).toBeVisible();
  await expect(page.getByTestId("oral-open")).toHaveCount(0);
});

test("Ripresa dopo ricarica dal testo salvato e conflitto di revisione senza perdere la modifica", async ({ page, request }) => {
  await study(page);
  await ready(page);
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill("Testo di partenza.");
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await reads(page, "Testo di partenza.");
  await page.reload();
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await expect(page.getByTestId("oral-open")).toContainText("L'audio di prima non c'è più");
  await page.getByRole("button", { name: "Riprendi: Storia, Augusto" }).click();
  await reads(page, "Testo di partenza.");

  // Un'altra scheda cambia il testo.
  const h = await token(request);
  const [s] = (await openSessions(request)) as { turns: { id: string; revision: number; segments: { id: string }[] }[] }[];
  const t = s.turns[0];
  expect((await request.put(`/v1/oral/turns/${t.id}/text`, { headers: h, data: {
    revision: t.revision, segments: [{ id: t.segments[0].id, text: "Cambiato altrove.", unresolved: false }], manual: null,
  } })).ok()).toBe(true);
  await page.getByRole("button", { name: /Il microfono ha capito male/ }).click();
  await page.getByRole("textbox", { name: "Testo della parte 1" }).fill("La mia correzione.");
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-conflict")).toContainText("La tua modifica è ancora qui");
  await expect(page.getByRole("textbox", { name: "Testo della parte 1" })).toHaveValue("La mia correzione.");
  await page.getByRole("button", { name: "Riapplica la mia modifica" }).click();
  await expect(page.getByTestId("oral-conflict")).toHaveCount(0);
  await reads(page, "La mia correzione.");
});

test("OR02 · motore fermo: si riascolta, non parte niente, poi si riprova", async ({ page, request, baseURL, browserName }) => {
  needsMic(browserName);
  setStt(null);
  await engine(request, "OFF");
  const posted: string[] = [];
  const outside: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/v1/oral/") && r.method() !== "GET") posted.push(`${r.method()} ${r.url()}`);
    if (!r.url().startsWith(baseURL!) && !r.url().startsWith("blob:") && !r.url().startsWith("data:")) outside.push(r.url());
  });
  await study(page);
  await ready(page);
  await expect(page.getByTestId("oral-destination")).toContainText("La trascrizione ora non è disponibile");
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await page.waitForTimeout(2500);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-off")).toContainText("non è stata inviata");
  await expect(page.getByLabel("Riascolta la parte 1")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Scrivi quello che hai detto" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Conferma testo" })).toBeDisabled();
  await page.getByRole("button", { name: "Riprova la trascrizione" }).click(); // ancora fermo
  await expect(page.getByTestId("oral-off")).toBeVisible();
  expect(posted).toEqual([]);

  setStt(SCENARIO);
  await engine(request, "REPLAY");
  await page.getByRole("button", { name: "Riprova la trascrizione" }).click();
  await reads(page, "secondo triumvirato");
  await expect(page.getByLabel("Riascolta la parte 1")).toBeVisible();
  expect(outside).toEqual([]);
});

test("OR02 · una parte non riuscita si riprova da sola", async ({ page, request, browserName }) => {
  needsMic(browserName);
  setStt({ default: { outcome: "UNAVAILABLE" } });
  await engine(request, "REPLAY");
  await study(page);
  await ready(page);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await page.waitForTimeout(1500);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByRole("button", { name: "Riprova la trascrizione della parte 1" })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("textbox", { name: "Scrivi tu la parte 1" })).toBeVisible();
  setStt(SCENARIO);
  await page.getByRole("button", { name: "Riprova la trascrizione della parte 1" }).click();
  await reads(page, "secondo triumvirato");
});

test("OR03 · pausa, ripresa e scarto: microfono spento e nessuna copia", async ({ page, request, browserName }) => {
  needsMic(browserName);
  const posted: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/v1/oral/") && r.method() !== "GET") posted.push(r.method()); });
  await study(page);
  await ready(page);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await page.waitForTimeout(2000);
  await page.getByRole("button", { name: "Pausa" }).click();
  await expect(page.getByRole("heading", { name: "In pausa" })).toBeFocused();
  expect(await tracks(page)).toEqual(["ended"]);
  await expect(page.getByTestId("oral-available")).toContainText("0:02");
  await page.waitForTimeout(5000); // ciò che si dice qui non esiste
  await page.getByRole("button", { name: "Riprendi" }).click();
  await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeVisible();
  expect(await tracks(page)).toEqual(["ended", "live"]);
  await page.waitForTimeout(2000);

  // App in secondo piano: si ferma da sola e non riparte.
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(page.getByRole("heading", { name: "Interrotto" })).toBeFocused();
  await expect(page.getByTestId("oral-available")).toContainText("0:04");
  await page.evaluate(() => {
    delete (document as unknown as { visibilityState?: string }).visibilityState;
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.waitForTimeout(500);
  expect(await tracks(page)).toEqual(["ended", "ended"]);

  await page.getByRole("button", { name: "Scarta" }).click();
  await expect(page.getByRole("heading", { name: "Cosa vuoi ripetere?" })).toBeVisible();
  expect(await tracks(page)).toEqual(["ended", "ended"]);
  await expect(page.locator("audio")).toHaveCount(0);
  expect(posted).toEqual([]);
  expect(await openSessions(request)).toEqual([]);
  expect(await stored(page)).not.toMatch(/BLOB audio|Augusto/);
});

test("OR03 · le pause non entrano nell'audio; uscire chiede prima e spegne il microfono", async ({ page, browserName }) => {
  needsMic(browserName);
  setStt(SCENARIO);
  await study(page);
  await ready(page);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await page.waitForTimeout(2000);
  await page.getByRole("button", { name: "Pausa" }).click();
  await page.waitForTimeout(4000);
  await page.getByRole("button", { name: "Riprendi" }).click();
  await page.waitForTimeout(2000);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-text")).toHaveCount(2, { timeout: 15_000 });
  const seconds = await audioSeconds(page);
  expect(seconds).toHaveLength(2);
  expect(seconds[0] + seconds[1]).toBeGreaterThan(3);
  expect(seconds[0] + seconds[1]).toBeLessThan(6); // 8 secondi di orologio, 4 di pausa

  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.getByTestId("oral-leave")).toContainText("vanno persi");
  await page.getByRole("button", { name: "Resta" }).click();
  await expect(page.getByTestId("oral-review")).toBeVisible();

  // Di nuovo, mentre si registra.
  await page.getByRole("button", { name: "Scarta" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
  await page.getByRole("button", { name: "Avanti" }).click();
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeVisible();
  await page.getByRole("button", { name: "Oggi", exact: true }).click();
  await expect(page.getByTestId("oral-leave")).toBeVisible();
  expect((await tracks(page)).every((s) => s === "ended")).toBe(true);
  await page.getByRole("button", { name: "Esci dalla prova" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Studio" })).toHaveCount(0);
  expect((await tracks(page)).every((s) => s === "ended")).toBe(true);
});

test("La sessione di studio aperta non viene coperta: va in pausa solo se si apre «Ripeti»", async ({ page }) => {
  await study(page);
  await page.getByRole("button", { name: /^Inizia: / }).first().click();
  await expect(page.getByTestId("step")).toBeVisible();
  await expect(page.getByTestId("step")).toBeInViewport();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await expect(page.getByTestId("step")).toBeHidden();
  await page.getByRole("button", { name: "Torna a Studio" }).click();
  await expect(page.getByTestId("paused")).toBeVisible();
});

async function check(page: Page, name: string): Promise<void> {
  const { width } = page.viewportSize()!;
  expect(await page.evaluate(() => document.documentElement.scrollWidth), `larghezza · ${name}`).toBeLessThanOrEqual(width);
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`), `axe · ${name}`).toEqual([]);
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

test.describe("aspetto", () => {
  test.use({ deviceScaleFactor: 2 });

  const LAYOUTS = [
    { name: "ipad-verticale", width: 810, height: 1080, theme: "light" },
    { name: "ipad-orizzontale", width: 1080, height: 810, theme: "dark" },
    { name: "telefono", width: 390, height: 844, theme: "light" },
    { name: "telefono-scuro", width: 390, height: 844, theme: "dark" },
  ] as const;

  for (const l of LAYOUTS) {
    test(`axe e nessuno scorrimento orizzontale · ${l.name} ${l.theme}`, async ({ page, browserName }) => {
      test.setTimeout(90_000);
      mkdirSync(SHOTS, { recursive: true });
      await page.setViewportSize({ width: l.width, height: l.height });
      await page.emulateMedia({ colorScheme: l.theme });
      const mic = browserName === "chromium";
      if (!mic) await deny(page);
      await study(page);
      const shot = (n: string) => check(page, `${l.name}-${n}`);
      await expect(page.getByRole("button", { name: "Apri «Ripeti con Passo»" })).toBeVisible();
      await shot("01-studio");
      await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
      await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
      await page.getByRole("textbox", { name: "Argomento (facoltativo)" }).fill("Dalla Repubblica ad Augusto, con un titolo lungo");
      await shot("02-scelta");
      await page.getByRole("button", { name: "Avanti" }).click();
      await expect(page.getByTestId("oral-ready")).toBeVisible();
      await shot("03-pronto");
      if (mic) {
        await page.getByRole("button", { name: "Inizia a ripetere" }).click();
        await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeVisible();
        await page.waitForTimeout(1500);
        await shot("04-ascolto");
        await page.getByRole("button", { name: "Pausa" }).click();
        await expect(page.getByRole("heading", { name: "In pausa" })).toBeVisible();
        await shot("05-pausa");
        await page.getByRole("button", { name: "Riprendi" }).click();
        await page.waitForTimeout(1200);
        await page.evaluate(() => {
          Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
          document.dispatchEvent(new Event("visibilitychange"));
        });
        await expect(page.getByRole("heading", { name: "Interrotto" })).toBeVisible();
        await shot("06-interrotto");
        await page.evaluate(() => { delete (document as unknown as { visibilityState?: string }).visibilityState; });
        await page.getByRole("button", { name: "Ho finito" }).click();
        await expect(page.getByTestId("oral-text")).toHaveCount(2, { timeout: 15_000 });
      } else {
        await page.getByRole("button", { name: "Inizia a ripetere" }).click();
        await expect(page.getByTestId("oral-manual")).toBeVisible();
        await shot("04-manuale");
        await page.getByRole("textbox", { name: "Il tuo testo" }).fill(HEARD);
        await page.getByRole("button", { name: "Rileggi e conferma" }).click();
        await expect(page.getByTestId("oral-text")).toBeVisible();
      }
      await shot("07-revisione");
      await page.getByRole("button", { name: /Il microfono ha capito male/ }).first().click();
      await shot("08-correzione");
      await page.getByRole("button", { name: "Conferma testo" }).click();
      await expect(page.getByTestId("oral-done")).toBeVisible();
      await shot("09-confermato");
    });
  }
});

test("OR01 col motore vero · voce sintetica, 20 secondi di silenzio, testo dal motore locale", async ({ page, request, browserName }) => {
  needsMic(browserName);
  test.skip(!LOCAL, "Serve passo-stt in LOCAL con un modello: PASSO_E2E_STT_LOCAL=1");
  test.setTimeout(300_000);
  await engine(request, "LOCAL");
  await study(page);
  await ready(page);
  await expect(page.getByTestId("oral-replay")).toHaveCount(0);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await page.waitForTimeout(35_500); // la traccia intera: frase, 20 secondi di silenzio, frase
  await expect(page.getByRole("heading", { name: "Ti sto ascoltando" })).toBeVisible();
  const started = Date.now();
  await page.getByRole("button", { name: "Ho finito" }).click();
  // Il motore sbaglia qualche lettera («triunvirato»): è il motivo della revisione, non lo si pretende perfetto.
  await reads(page, /triu[mn]virato/i, 240_000);
  await reads(page, /Cleopatra/i);
  console.log(`motore vero: testo dopo ${((Date.now() - started) / 1000).toFixed(1)} s: ${await said(page)}`);
  await expect(page.getByLabel("Riascolta la parte 1")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/motore-vero-revisione.png`, fullPage: true });
  await page.getByRole("button", { name: /Il microfono ha capito male/ }).click();
  const box = page.getByRole("textbox", { name: "Testo della parte 1" });
  await box.fill(`${await box.inputValue()} Corretto a mano.`);
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-turn")).toContainText("Corretto a mano.");
});
