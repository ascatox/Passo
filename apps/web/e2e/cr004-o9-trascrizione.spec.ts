import { expect, test as base, type APIRequestContext, type Page } from "@playwright/test";
import { createServer, type Server } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { login, PASSWORD, resetHousehold, setStt, sttEngine, token } from "./helpers";
import { check } from "./oral-helpers";

// CR-004 O9 · trascrizione con un modello esterno. Il fornitore è finto e vive in questa prova (porta 8290): il core
// lo chiama al posto di quelli veri con PASSO_STT_REMOTE_BASE_URL, che vale solo in locale (in compose vedi
// compose.ci.yaml). Prima di scrivere una chiave si controlla che il core dica «fornitore di prova»: se non è così la
// prova fallisce subito e nessuna chiamata vera parte. La registrazione con il microfono finto esiste solo in Chromium.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VOICE = path.resolve(HERE, "..", "..", "..", "synthetic", "oral", "due-frasi-20s-silenzio.wav");
const PORT = 8290;
const KEY = "sk-or-prova-CANARINO-0123456789abcdef";
const REFUSED = "sk-or-prova-RIFIUTATA-0123456789abcdef";
const MODEL = "mistralai/voxtral-small-transcribe-3-1";
const HEARD = "Nel 31 avanti Cristo Ottaviano non perse ad Azio.";

const test = base.extend({
  launchOptions: [async ({ browserName, launchOptions }, use) => {
    await use(browserName !== "chromium" ? launchOptions : {
      ...launchOptions,
      args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${VOICE}`],
    });
  }, { scope: "worker" }],
});

interface Sent { path: string; auth: string; body: string }
let sent: Sent[] = [];
let transcribeStatus = 200;
let server: Server;

test.beforeAll(async () => {
  server = createServer((req, res) => {
    const chunks: Buffer[] = [];
    req.on("data", (c: Buffer) => chunks.push(c));
    req.on("end", () => {
      const url = req.url ?? "";
      const auth = req.headers.authorization ?? "";
      sent.push({ path: `${req.method} ${url}`, auth, body: Buffer.concat(chunks).toString("utf8") });
      const reply = (status: number, body: object) => {
        res.writeHead(status, { "Content-Type": "application/json" });
        res.end(JSON.stringify(body));
      };
      if (auth.includes("RIFIUTATA")) return reply(401, {});
      if (url === "/api/v1/key") return reply(200, { data: {} });
      if (url.startsWith("/api/v1/models")) return reply(200, { data: [{ id: MODEL }] });
      if (url === "/api/v1/endpoints/zdr") return reply(200, { data: [{ model_id: MODEL }] });
      if (url === "/api/v1/audio/transcriptions") {
        return reply(transcribeStatus, transcribeStatus === 200 ? { text: HEARD } : {});
      }
      return reply(404, {});
    });
  });
  await new Promise<void>((ok, ko) => server.once("error", ko).listen(PORT, "0.0.0.0", ok));
});
test.afterAll(async () => {
  resetHousehold("fam-1", true); // nessuna chiave resta per le altre prove
  setStt(null);
  await new Promise((ok) => server.close(ok));
});

test.beforeEach(async ({ request }) => {
  sent = [];
  transcribeStatus = 200;
  resetHousehold("fam-1", true);
  setStt(null); // il motore locale non serve: decide la scelta della famiglia
  const r = await request.get("/v1/household/oral-stt", { headers: await token(request) });
  expect((await r.json()).testProvider, "il core deve usare il fornitore finto: PASSO_STT_REMOTE_BASE_URL").toBe(true);
});

/** La chiave salvata via API, come farebbe l'adulto appena entrato. */
async function configure(request: APIRequestContext): Promise<void> {
  const r = await request.put("/v1/household/oral-stt", {
    headers: await token(request),
    data: { provider: "OPENROUTER", model: MODEL, key: KEY, acceptSend: true },
  });
  expect(r.ok(), await r.text()).toBe(true);
}

async function start(page: Page): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible({ timeout: 20_000 });
}

async function profile(page: Page) {
  await page.getByRole("button", { name: "Profilo", exact: true }).click();
  const box = page.getByTestId("stt-settings");
  await expect(box).toBeVisible();
  return box;
}

async function ready(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
  await page.getByRole("button", { name: "Avanti" }).click();
  await expect(page.getByTestId("oral-ready")).toBeVisible();
}

/** Niente della chiave resta nella pagina o nella memoria del browser. */
async function noKey(page: Page): Promise<void> {
  const all = await page.evaluate(() => [document.documentElement.outerHTML, JSON.stringify(localStorage),
    JSON.stringify(sessionStorage),
    ...[...document.querySelectorAll("input")].map((i) => i.value)].join("\n"));
  expect(all).not.toContain("CANARINO");
  expect(all).not.toContain("RIFIUTATA");
}

test("Profilo · l'adulto salva, cambia e toglie la chiave", async ({ page }) => {
  await start(page);
  const box = await profile(page);
  const save = box.getByRole("button", { name: "Salva e prova" });
  await expect(box.getByLabel("Fornitore")).toHaveValue("OPENROUTER");
  await expect(box.getByLabel("Modello")).toHaveValue(MODEL);
  await expect(box.getByLabel("Chiave di OpenRouter")).toHaveAttribute("autocomplete", "off");
  await expect(box).toContainText("metti un limite di spesa");
  await expect(save).toBeDisabled();

  const fill = async (key: string, password: string) => {
    await box.getByLabel("Chiave di OpenRouter").fill(key);
    await box.getByRole("checkbox", { name: /parta verso OpenRouter per diventare testo/ }).check();
    await box.getByLabel("Password dell'adulto per la trascrizione").fill(password);
    await save.click();
  };
  await fill(KEY, "password-sbagliata");
  await expect(box.getByRole("status")).toHaveText("La password non è corretta.");
  await expect(box.getByLabel("Chiave di OpenRouter")).toHaveValue("");
  expect(sent).toEqual([]);

  await fill(REFUSED, PASSWORD);
  await expect(box.getByRole("status")).toHaveText("OpenRouter non accetta questa chiave.");
  await noKey(page);

  await fill(KEY, PASSWORD);
  await expect(box.getByRole("status")).toHaveText("Chiave salvata e provata.");
  await expect(box.getByRole("heading", { name: "Trascrizione della voce" })).toBeFocused();
  await expect(box.getByTestId("stt-current")).toContainText("finisce con cdef");
  await expect(box.getByTestId("stt-current")).toContainText(MODEL);
  await noKey(page);

  await box.getByRole("button", { name: "Cambia" }).click();
  await expect(box.getByLabel("Fornitore")).toBeFocused();
  await expect(box.getByLabel("Chiave di OpenRouter")).toHaveValue("");
  await expect(box).toContainText("Lascia vuoto per tenere quella salvata");
  await box.getByRole("checkbox", { name: /parta verso/ }).check();
  await box.getByLabel("Password dell'adulto per la trascrizione").fill(PASSWORD);
  sent = [];
  await save.click();
  await expect(box.getByRole("status")).toHaveText("Chiave salvata e provata.");
  expect(sent[0].auth).toBe(`Bearer ${KEY}`);

  await box.getByRole("button", { name: "Togli la chiave" }).click();
  await box.getByRole("button", { name: "Annulla" }).click();
  await expect(box.getByRole("button", { name: "Togli la chiave" })).toBeFocused();
  await box.getByRole("button", { name: "Togli la chiave" }).click();
  await box.getByLabel("Password dell'adulto per togliere la chiave").fill(PASSWORD);
  await box.getByRole("button", { name: "Sì, togli la chiave" }).click();
  await expect(box.getByRole("status")).toHaveText("Chiave tolta.");
  await expect(box.getByTestId("stt-current")).toHaveCount(0);
});

test("Ripeti · senza chiave dice dove accenderla e resta la scrittura a mano", async ({ page, request }) => {
  await sttEngine(request, "OFF"); // il motore locale di una prova precedente può risultare ancora pronto
  await start(page);
  await ready(page);
  await expect(page.getByTestId("oral-turn-on"))
    .toHaveText("Un adulto può accenderla in Profilo › Trascrizione della voce.");
  await expect(page.getByRole("button", { name: "Scrivo il testo a mano" })).toBeVisible();
});

test("Ripeti · la voce va al fornitore scelto, il testo si rilegge; il credito finito si spiega", async ({ page, request, browserName }) => {
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium (WebKit non ne ha uno)");
  await configure(request);
  await start(page);
  await ready(page);
  await expect(page.getByTestId("oral-destination"))
    .toContainText("La voce va a OpenRouter per diventare testo. Passo non la conserva.");
  sent = [];
  transcribeStatus = 402;
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await page.waitForTimeout(2000);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-review")).toContainText("è finito il credito", { timeout: 15_000 });
  await expect(page.getByRole("textbox", { name: "Scrivi tu la parte 1" })).toBeVisible();

  transcribeStatus = 200;
  await page.getByRole("button", { name: "Riprova la trascrizione della parte 1" }).click();
  await expect(page.getByTestId("oral-text")).toContainText("Ottaviano", { timeout: 15_000 });
  await expect(page.getByTestId("oral-review"))
    .toContainText("Il modello non segnala i punti incerti: rileggi nomi e date.");
  await expect(page.locator("mark.uncertain")).toHaveCount(0);
  await expect(page.locator("mark.negation")).toContainText("non");
  await expect(page.locator("mark.date")).toContainText("31 avanti Cristo");

  const calls = sent.filter((s) => s.path === "POST /api/v1/audio/transcriptions");
  expect(calls).toHaveLength(2);
  const body = JSON.parse(calls[1].body);
  expect(calls[1].auth).toBe(`Bearer ${KEY}`);
  expect(body.provider).toEqual({ data_collection: "deny", zdr: true });
  expect([body.model, body.language, body.input_audio.format]).toEqual([MODEL, "it", "webm"]);
  expect(Buffer.from(body.input_audio.data, "base64").length).toBeGreaterThan(1000);
  await noKey(page);
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(page.getByTestId("oral-done")).toBeVisible();
});

test.describe("aspetto", () => {
  test.use({ deviceScaleFactor: 2 });
  const LAYOUTS = [
    { name: "telefono", width: 390, height: 844, theme: "light" },
    { name: "telefono-scuro", width: 390, height: 844, theme: "dark" },
    { name: "ipad-verticale", width: 810, height: 1080, theme: "light" },
    { name: "ipad-orizzontale", width: 1080, height: 810, theme: "dark" },
  ] as const;

  for (const l of LAYOUTS) {
    test(`Profilo e «Pronto» · axe e nessuno scorrimento · ${l.name}`, async ({ page, request, browserName }) => {
      await page.setViewportSize({ width: l.width, height: l.height });
      await page.emulateMedia({ colorScheme: l.theme, reducedMotion: "reduce" });
      const shot = (n: string) => check(page, `o9-${browserName}-${l.name}-${n}`);
      await start(page);
      await ready(page);
      await shot("pronto-senza-chiave");
      let box = await profile(page);
      await box.scrollIntoViewIfNeeded();
      await shot("profilo-da-impostare");
      await configure(request);
      await page.getByRole("button", { name: "Oggi", exact: true }).click();
      box = await profile(page);
      await expect(box.getByTestId("stt-current")).toBeVisible();
      await shot("profilo-salvata");
      await box.getByRole("button", { name: "Togli la chiave" }).click();
      await shot("profilo-togli");
      await page.getByRole("button", { name: "Oggi", exact: true }).click();
      await ready(page);
      await expect(page.getByTestId("oral-destination")).toContainText("La voce va a OpenRouter");
      await shot("pronto-fornitore");
    });
  }
});
