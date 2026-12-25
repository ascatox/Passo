import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resetHousehold, setFault, setStt } from "./helpers";
import { AZIO, C1, confirmPoints, FILIPPI, listened, openOral, pick, shots, upload, write } from "./oral-helpers";

// CR-004 O6 · voce del tutor. OR16: la domanda si ascolta, la risposta parte solo a voce ferma, e nel testo non c'è
// la domanda. OR17: interrompere e riascoltare non crea turni né aiuti. OR18: senza voce si fa tutto per iscritto.
// Il sintetizzatore è finto (registra l'ordine degli eventi): la voce vera di un dispositivo non è provata qui.

/** Voci vere: il motore locale (PASSO_E2E_STT_LOCAL=1 e passo-stt in LOCAL), su una traccia con la sola risposta. */
const REAL = process.env.PASSO_E2E_STT_LOCAL === "1";

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

interface Event { e: "speak" | "cancel" | "end" | "mic" | "mic-off"; t: number; text?: string; voice?: string }
interface Fake { voices: { name: string; lang: string; localService: boolean }[] | null; speakMs: number; mic: string | null }

const LOCAL = { name: "Voce di prova", lang: "it-IT", localService: true };

/** Sintetizzatore finto e, se richiesto, microfono finto: tono continuo oppure una traccia registrata. */
async function fake(page: Page, { voices = [LOCAL], speakMs = 60_000, mic = null }: Partial<Fake> = {}): Promise<void> {
  if (mic !== null) await page.context().grantPermissions(["microphone"]);
  await page.addInitScript((o: Fake) => {
    const log: Event[] = [];
    Object.assign(window, { __log: log });
    const note = (e: Event["e"], extra: Partial<Event> = {}) => log.push({ e, t: performance.now(), ...extra });
    if (o.voices === null) {
      Object.defineProperty(window, "speechSynthesis", { configurable: true, value: undefined });
    } else {
      interface U { text: string; voice: { name: string } | null; onend?: () => void; onerror?: (e: object) => void }
      let current: U | null = null;
      let timer = 0;
      Object.defineProperty(window, "SpeechSynthesisUtterance", { configurable: true, value: class {
        voice = null;
        lang = "";
        constructor(public text: string) {}
      } });
      Object.defineProperty(window, "speechSynthesis", { configurable: true, value: {
        getVoices: () => o.voices,
        speak(u: U) {
          current = u;
          note("speak", { text: u.text, voice: u.voice?.name });
          timer = window.setTimeout(() => { current = null; note("end"); u.onend?.(); }, o.speakMs);
        },
        cancel() {
          const u = current;
          if (!u) return;
          note("cancel");
          window.clearTimeout(timer);
          current = null;
          window.setTimeout(() => { note("end"); u.onerror?.({ error: "canceled" }); }, 150);
        },
        resume() {},
        addEventListener() {},
        removeEventListener() {},
      } });
    }
    if (o.mic === null) return;
    navigator.mediaDevices.getUserMedia = async () => {
      note("mic");
      const ctx = new AudioContext();
      const out = ctx.createMediaStreamDestination();
      if (o.mic === "tone") {
        const tone = ctx.createOscillator();
        tone.connect(out);
        tone.start();
      } else {
        const bytes = Uint8Array.from(atob(o.mic!), (c) => c.charCodeAt(0));
        const source = ctx.createBufferSource();
        source.buffer = await ctx.decodeAudioData(bytes.buffer);
        source.connect(out);
        source.start(ctx.currentTime + 0.3);
        Object.assign(window, { __seconds: source.buffer.duration });
      }
      for (const track of out.stream.getTracks()) {
        const stop = track.stop.bind(track);
        track.stop = () => { note("mic-off"); stop(); };
      }
      return out.stream;
    };
  }, { voices, speakMs, mic });
}

const log = (page: Page): Promise<Event[]> => page.evaluate(() => (window as unknown as { __log: Event[] }).__log);
const events = async (page: Page) => (await log(page)).map((x) => x.e);

/** Voce e microfono non sono mai accesi insieme, e il microfono si apre almeno 0,3 s dopo la fine della voce. */
async function neverTogether(page: Page): Promise<void> {
  let speaking = false;
  let mic = false;
  let quietAt = -Infinity;
  for (const x of await log(page)) {
    if (x.e === "speak") {
      expect(mic, "parla a microfono aperto").toBe(false);
      speaking = true;
    } else if (x.e === "end") {
      speaking = false;
      quietAt = x.t;
    } else if (x.e === "mic") {
      expect(speaking, "microfono aperto mentre parla").toBe(false);
      expect(x.t - quietAt, "margine dopo la voce").toBeGreaterThanOrEqual(295);
      mic = true;
    } else if (x.e === "mic-off") mic = false;
  }
}

const question = (page: Page) => page.getByTestId("oral-question").getByRole("heading");

/** «Interrogami» fino alla domanda su Filippi. */
async function filippi(page: Page): Promise<void> {
  await openOral(page);
  await page.getByRole("radio", { name: /Interrogami/ }).check();
  await pick(page);
  await confirmPoints(page);
  await page.getByRole("button", { name: "Inizia l'interrogazione" }).click();
  await write(page, "Scrivo la risposta", `${C1} ${AZIO}`);
  await expect(question(page)).toHaveText("Che cosa avvenne a Filippi?");
}

async function session(request: APIRequestContext, h: Record<string, string>) {
  const [profile] = await (await request.get("/v1/profiles", { headers: h })).json();
  const [open] = await (await request.get(`/v1/profiles/${profile.id}/oral?open=true`, { headers: h })).json();
  return open as { turns: { role: string }[]; hints: unknown[] };
}

test("OR16 · avviando la risposta la voce si ferma prima del microfono, e non si riaccende niente da solo", async ({ page, request, browserName }) => {
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium");
  setStt({ default: { text: FILIPPI, durationMs: 5000 } });
  await fake(page, { mic: "tone" });
  await upload(request);
  await filippi(page);
  expect(await events(page)).toEqual([]); // spenta all'inizio: non legge da sola

  await page.getByRole("button", { name: "Ascolta la domanda" }).click();
  await expect(page.getByRole("button", { name: "Ferma la domanda" })).toBeVisible();
  await page.getByRole("button", { name: "Rispondi a voce" }).click();
  await expect(page.getByTestId("oral-record")).toHaveAttribute("data-state", "recording");
  expect(await events(page)).toEqual(["speak", "cancel", "end", "mic"]);
  await expect(page.getByRole("button", { name: "Riascolta la domanda" })).toBeDisabled(); // mentre registra non parla

  await page.waitForTimeout(800);
  await page.getByRole("button", { name: "Pausa" }).click();
  await page.getByRole("button", { name: "Riascolta la domanda" }).click(); // in pausa il microfono è spento
  await expect(page.getByRole("button", { name: "Ferma la domanda" })).toBeVisible();
  await page.getByRole("button", { name: "Riprendi" }).click();
  await expect(page.getByTestId("oral-record")).toHaveAttribute("data-state", "recording");
  await page.waitForTimeout(800);
  await neverTogether(page);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-review").getByTestId("oral-text").first()).toContainText("sconfissero");
  for (const t of await page.getByTestId("oral-review").getByTestId("oral-text").allInnerTexts()) {
    expect(t).not.toContain("Che cosa avvenne");
  }
  await neverTogether(page);
});

test("finita la voce il microfono resta spento, e la lettura automatica è una scelta", async ({ page, request, browserName }) => {
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium");
  await fake(page, { mic: "tone", speakMs: 200 });
  await upload(request);
  await filippi(page);
  await page.getByRole("button", { name: "Ascolta la domanda" }).click();
  await expect(page.getByRole("button", { name: "Riascolta la domanda" })).toBeVisible();
  await page.waitForTimeout(1500);
  expect(await events(page)).toEqual(["speak", "end"]);

  const auto = page.getByRole("checkbox", { name: "Leggi le domande ad alta voce" });
  await expect(auto).not.toBeChecked();
  await auto.check();
  await page.getByRole("button", { name: "Salta" }).click();
  await expect.poll(async () => (await log(page)).filter((x) => x.e === "speak").length).toBe(2);
  const last = (await log(page)).filter((x) => x.e === "speak").at(-1)!;
  expect(last.text).toBe(await question(page).innerText());
  expect((await events(page)).includes("mic")).toBe(false);
});

test("OR17 · interrompere e riascoltare: un solo turno, nessun aiuto in più", async ({ page, request }) => {
  await fake(page);
  const h = await upload(request);
  await filippi(page);
  const before = await session(request, h);
  await page.getByRole("button", { name: "Ascolta la domanda" }).click();
  await page.getByRole("button", { name: "Ferma la domanda" }).click();
  await page.getByRole("button", { name: "Riascolta la domanda" }).click();
  await page.getByRole("button", { name: "Ferma la domanda" }).click();
  expect((await log(page)).filter((x) => x.e === "speak").map((x) => x.voice)).toEqual(["Voce di prova", "Voce di prova"]);
  const after = await session(request, h);
  expect(after.turns).toEqual(before.turns);
  expect(after.turns.filter((t) => t.role === "TUTOR")).toHaveLength(2); // la domanda di partenza e Filippi
  expect(after.hints).toEqual([]);

  // Un indizio già aperto si può far leggere: il conteggio non cambia.
  await page.getByRole("button", { name: "Mi serve un indizio" }).click();
  await expect(page.getByTestId("oral-hint")).toHaveCount(1);
  await expect.poll(async () => (await session(request, h)).hints).toMatchObject([{ opened: true }]);
  const opened = (await session(request, h)).hints;
  await page.getByRole("button", { name: "Ascolta l'indizio" }).click();
  await page.getByRole("button", { name: "Ferma l'indizio" }).click();
  await page.getByRole("button", { name: "Riascolta l'indizio" }).click();
  expect((await session(request, h)).hints).toEqual(opened);
  await shots(page, "voce-domanda");

  // Cambiando schermata la voce si ferma.
  await page.getByRole("button", { name: "Ascolta la domanda" }).or(page.getByRole("button", { name: "Riascolta la domanda" }))
    .click();
  // La lettura dell'indizio si è interrotta e la sua fine è arrivata: ora parla solo la domanda.
  await expect.poll(async () => (await events(page)).slice(-3)).toEqual(["cancel", "speak", "end"]);
  await page.getByRole("button", { name: "Scrivo la risposta" }).click();
  await expect.poll(async () => (await events(page)).slice(-2)).toEqual(["cancel", "end"]);
});

for (const [name, voices] of [["senza sintetizzatore", null],
  ["solo voci di rete", [{ name: "Rete", lang: "it-IT", localService: false }]]] as const) {
  test(`OR18 · ${name}: l'interrogazione si completa per iscritto e le risposte restano`, async ({ page, request }) => {
    await fake(page, { voices: voices === null ? null : [...voices] });
    await upload(request);
    await filippi(page);
    await expect(page.getByTestId("oral-voice-off")).toContainText("le domande restano scritte", { timeout: 6000 });
    await expect(page.getByRole("button", { name: /Ascolta/ })).toHaveCount(0);
    if (voices === null) await shots(page, "senza-voce");
    await write(page, "Scrivo la risposta", FILIPPI);
    await expect(question(page)).toHaveText("Quale titolo ricevette Ottaviano, da chi e quando?");
    await write(page, "Scrivo la risposta", "Il Senato diede a Ottaviano il titolo di Augusto nel 27 a.C.");
    await expect(page.getByTestId("oral-feedback").or(page.getByTestId("oral-question"))).toBeVisible();
    if (await page.getByTestId("oral-question").isVisible()) await page.getByRole("button", { name: "Basta così" }).click();
    await page.getByRole("button", { name: "Vedi il testo" }).click();
    await expect(page.getByTestId("oral-turn")).toHaveCount(3);
    await expect(page.getByTestId("oral-done")).toContainText("Bruto e Cassio");
    expect(await events(page)).toEqual([]);
  });
}

test("OR16 col motore vero · la traccia ha solo la risposta, il testo non contiene la domanda", async ({ page, request, browserName }) => {
  test.skip(!REAL || browserName !== "chromium", "Serve passo-stt in LOCAL (PASSO_E2E_STT_LOCAL=1)");
  test.setTimeout(240_000);
  const wav = readFileSync(process.env.PASSO_E2E_WAV ?? "/tmp/tts/risposta-o6.wav").toString("base64");
  await fake(page, { mic: wav });
  await upload(request);
  await listened(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Prova una domanda" }).click();
  await expect(question(page)).toHaveText("Che cosa avvenne a Filippi?");
  await page.getByRole("button", { name: "Ascolta la domanda" }).click();
  await page.getByRole("button", { name: "Rispondi a voce" }).click();
  await page.waitForFunction(() => (window as unknown as { __seconds?: number }).__seconds !== undefined);
  const seconds = await page.evaluate(() => (window as unknown as { __seconds: number }).__seconds);
  await page.waitForTimeout((seconds + 1) * 1000);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-review").getByTestId("oral-text").first()).toBeVisible({ timeout: 120_000 });
  const heard = (await page.getByTestId("oral-review").getByTestId("oral-text").allInnerTexts()).join(" ");
  console.log("trascritto:", heard);
  expect(heard).toMatch(/Bruto|Cassio|Antonio/);
  expect(heard).not.toMatch(/Che cosa|avvenne|Filippi\?/i);
  await neverTogether(page);
});
