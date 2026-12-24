import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { login, resetHousehold, setFault, setStt, shotsDir, token } from "./helpers";

// CR-004 O4 · riscontro e nuova prova. Giorno 1 della CR (paragrafo 7): «Asio» corretto, C1 e C3 riusciti, C2 non
// menzionato, C4 parziale. OR10: cinque omissioni, due priorità, nessun numero. OR11: si ripete solo un punto.
// OR12: si contesta, si rettifica, si ricalcola, si chiude senza programmare niente.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIAL = path.resolve(HERE, "..", "..", "..", "synthetic", "materials", "repubblica-augusto.pdf");
const SHOTS = process.env.PASSO_SHOTS_DIR ?? shotsDir;
const C1 = "Nel 43 avanti Cristo Antonio, Lepido e Ottaviano si unirono nel secondo triumvirato.";
const AZIO = "Nel 31 avanti Cristo Ottaviano vinse contro Antonio e Cleopatra ad Azio. Poi Ottaviano diventò il più potente.";
const FILIPPI = "Nel 42 a.C. Antonio e Ottaviano sconfissero Bruto e Cassio.";
const TITLE = "Nel 27 a.C. il Senato diede a Ottaviano il titolo di Augusto.";
/** Voci vere: il motore locale (PASSO_E2E_STT_LOCAL=1 e passo-stt in LOCAL), su una traccia sintetica. */
const REAL = process.env.PASSO_E2E_STT_LOCAL === "1";

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

async function upload(request: APIRequestContext): Promise<Record<string, string>> {
  const h = await token(request);
  const data = readFileSync(MATERIAL);
  const ticket = await (await request.post("/v1/sources/uploads", {
    headers: { ...h, "Idempotency-Key": key() },
    data: { mime: "application/pdf", size: data.length, sha256: createHash("sha256").update(data).digest("hex") },
  })).json();
  expect((await request.put(ticket.uploadUrl, { data })).status()).toBe(204);
  expect((await request.post(`/v1/sources/${ticket.source.id}/complete`, { headers: h })).ok()).toBe(true);
  return h;
}

async function start(page: Page, pages: number[]): Promise<void> {
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByRole("textbox", { name: /materia/i }).fill("Storia");
  await page.getByRole("button", { name: "Avanti" }).click();
  await page.getByRole("button", { name: "Scegli il materiale" }).click();
  const box = page.getByTestId("oral-material");
  await box.getByRole("checkbox", { name: /Dalla Repubblica ad Augusto/ }).check();
  for (const n of [1, 2, 3, 4]) {
    await box.getByRole("checkbox", { name: `Pagina ${n}`, exact: true }).setChecked(pages.includes(n));
  }
  await box.getByRole("button", { name: "Usa questo materiale" }).click();
}

async function write(page: Page, button: string, text: string): Promise<void> {
  await page.getByRole("button", { name: button }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill(text);
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await page.getByRole("button", { name: "Conferma testo" }).click();
}

/** Dalla risposta confermata al riscontro: punti controllati, confermati, confronto. */
async function feedback(page: Page, points: number): Promise<void> {
  await page.getByRole("button", { name: "Controlla i punti attesi" }).click();
  await expect(page.getByTestId("oral-concept")).toHaveCount(points);
  await page.getByRole("button", { name: "Confermo questi punti" }).click();
  await expect(page.getByTestId("oral-confirmed")).toBeVisible();
  await page.getByRole("button", { name: "Torna indietro" }).click();
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  await expect(page.getByRole("heading", { name: "Com'è andata" })).toBeFocused();
}

async function answer(page: Page, text: string, pages = [1, 2], points = 4): Promise<void> {
  await start(page, pages);
  await write(page, "Scrivo il testo a mano", text);
  await expect(page.getByTestId("oral-done")).toBeVisible();
  await feedback(page, points);
}

const block = (page: Page, name: string) => page.getByRole("region", { name });

async function check(page: Page, name: string): Promise<void> {
  const { width } = page.viewportSize()!;
  expect(await page.evaluate(() => document.documentElement.scrollWidth), `larghezza · ${name}`).toBeLessThanOrEqual(width);
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`), `axe · ${name}`).toEqual([]);
  mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

async function shots(page: Page, name: string): Promise<void> {
  for (const [w, h] of [[810, 1080], [1080, 810], [390, 844]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await page.getByTestId("oral").scrollIntoViewIfNeeded();
    await check(page, `${name}-${w}x${h}`);
  }
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.waitForTimeout(400); // i colori cambiano con una transizione
  await check(page, `${name}-390x844-scuro`);
  await page.emulateMedia({ colorScheme: "light" });
  await page.setViewportSize({ width: 1080, height: 810 });
}

test("demo giorno 1 · «Asio» corretto, due punti riusciti, uno da completare, Filippi da verificare", async ({ page, request, browserName }) => {
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium");
  test.skip(REAL, "Con il motore vero vale la prova qui sotto");
  setStt({ default: { text: `${C1} ${AZIO.replace("Azio", "Asio")}`, uncertain: ["Asio"], durationMs: 30_000 } });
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
  await start(page, [1, 2]);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByRole("button", { name: "Ho finito" })).toBeVisible();
  await page.waitForTimeout(1500); // il silenzio non chiude niente
  await expect(page.getByTestId("oral-grid")).toHaveCount(0);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-review")).toContainText("Asio");
  await page.getByRole("button", { name: /correggi la parte 1/ }).click();
  await page.getByRole("textbox", { name: "Testo della parte 1" }).fill(`${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await feedback(page, 4);

  const card = page.getByTestId("oral-feedback");
  await expect(block(page, "Hai spiegato bene")).toContainText("Il secondo triumvirato");
  await expect(block(page, "Hai spiegato bene")).toContainText("La battaglia di Azio");
  await expect(block(page, "Da completare")).toContainText("Il titolo di Augusto: manca una parte.");
  await expect(block(page, "Da verificare")).toContainText("La battaglia di Filippi: non ne abbiamo ancora parlato.");
  await expect(card).not.toContainText(/\d\s*%|voto|punteggio|Asio/i);
  await expect(card.locator("button.primary")).toHaveCount(1);
  await shots(page, "riscontro");

  await page.getByRole("button", { name: "Prova una domanda" }).click();
  await expect(page.getByRole("heading", { name: "Che cosa avvenne a Filippi?" })).toBeFocused();
  await shots(page, "domanda");
  await write(page, "Scrivo la risposta", FILIPPI);
  await expect(page.getByRole("heading", { name: "Com'è andata" })).toBeFocused();
  await expect(block(page, "Hai spiegato bene")).toContainText("Prima volta: non ne hai parlato. Dopo: spiegato.");
  await expect(block(page, "Da completare")).toContainText("Il titolo di Augusto");

  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await expect(page.getByRole("heading", { name: "Cosa vuoi conservare?" })).toBeFocused();
  await check(page, "chiusura-1080x810");
  await page.getByRole("button", { name: "Salva e chiudi" }).click();
  await expect(page.getByTestId("oral")).toHaveCount(0);
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByText("Prove concluse").click();
  await page.getByRole("button", { name: /Apri la prova: Storia/ }).click();
  await expect(page.getByTestId("oral-no-evidence")).toBeVisible();
  await expect(page.getByTestId("oral-outcome")).toHaveCount(4);
  await expect(page.getByTestId("oral-past")).not.toContainText("sconfissero");
  await check(page, "prova-conclusa-1080x810");
  await page.getByRole("button", { name: "Elimina questa prova" }).click();
  await expect(page.getByTestId("oral-past-list")).toHaveCount(0);
});

test("OR10 · cinque omissioni: due priorità, le altre consultabili, nessun numero", async ({ page, request }) => {
  await upload(request);
  await answer(page, `${C1} Augusto morì nel 14 d.C. e gli succedette Tiberio.`, [1, 2, 3, 4], 7);
  const todo = page.getByTestId("oral-feedback").locator(".oral-block:not(.good) p");
  await expect(todo).toHaveCount(2);
  await page.getByText("Altri punti").click();
  await expect(page.getByTestId("oral-others").locator("li")).toHaveCount(3);
  await expect(page.getByTestId("oral-feedback")).not.toContainText(/%|voto|punteggio|\d su \d/i);
});

test("OR11 · si ripete solo la conseguenza di Azio: la prima risposta resta", async ({ page, request }) => {
  await upload(request);
  await answer(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  const before = await page.locator('[data-concept="aug-azio"]').innerText();
  await page.getByRole("button", { name: "Ripeti solo questo punto: Il titolo di Augusto" }).click();
  await write(page, "Scrivo la risposta", TITLE);
  await expect(block(page, "Hai spiegato bene")).toContainText("Prima volta: da completare. Dopo: spiegato.");
  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  const titles = page.locator('[data-testid="oral-result"][data-concept="aug-titolo"]');
  await expect(titles).toHaveCount(2);
  await expect(titles.first()).toContainText("Prima volta");
  await expect(titles.first()).toContainText("Da completare");
  await expect(titles.last()).toContainText("Dopo");
  await expect(titles.last()).toContainText("Spiegato");
  expect(await page.locator('[data-concept="aug-azio"]').innerText()).toBe(before);
});

test("OR12 · contesta, rettifica, ricalcola e chiudi senza attività", async ({ page, request }) => {
  const h = await upload(request);
  await answer(page, "Nel 31 a.C. ad Azio Antonio sconfisse Ottaviano.");
  await expect(block(page, "Da verificare")).toContainText("La battaglia di Azio: la pagina dice una cosa diversa.");
  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  await page.getByRole("button", { name: "Contesta questa osservazione: La battaglia di Azio" }).click();
  await page.getByRole("textbox", { name: "Perché? (facoltativo)" }).fill("Mi sono espresso male");
  await page.getByRole("button", { name: "Conferma la contestazione" }).click();
  const contested = page.getByTestId("oral-result-contested");
  await expect(contested).toContainText("Mi sono espresso male");
  await page.getByRole("button", { name: "Torna al riscontro" }).click();
  await expect(page.getByTestId("oral-contested")).toContainText("La battaglia di Azio");
  await expect(block(page, "Da verificare")).not.toContainText("La battaglia di Azio");

  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  await contested.getByRole("button", { name: "Correggi il testo" }).click();
  await page.getByRole("button", { name: /correggi la parte 1/ }).click();
  await page.getByRole("textbox", { name: "Testo della parte 1" }).fill(AZIO);
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  await expect(block(page, "Hai spiegato bene")).toContainText("La battaglia di Azio");
  await expect(page.getByTestId("oral-contested")).toHaveCount(0);

  const plan = await (await request.get("/v1/commitments", { headers: h })).json();
  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await page.getByRole("button", { name: "Non conservare niente" }).click();
  await expect(page.getByTestId("oral")).toHaveCount(0);
  expect(await (await request.get("/v1/commitments", { headers: h })).json()).toEqual(plan);
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await expect(page.getByTestId("oral-past-list")).toHaveCount(0);
});

test("giorno 1 con il motore vocale vero · il percorso arriva al riscontro", async ({ page, request, browserName }) => {
  test.skip(!REAL || browserName !== "chromium", "Serve passo-stt in LOCAL (PASSO_E2E_STT_LOCAL=1)");
  test.setTimeout(240_000);
  const wav = readFileSync(process.env.PASSO_E2E_WAV ?? "/tmp/tts/demo-o4.wav").toString("base64");
  await page.context().grantPermissions(["microphone"]);
  await page.addInitScript((data) => {
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext();
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      const source = ctx.createBufferSource();
      source.buffer = await ctx.decodeAudioData(bytes.buffer);
      const out = ctx.createMediaStreamDestination();
      source.connect(out);
      source.start(ctx.currentTime + 0.3);
      (window as unknown as { __seconds: number }).__seconds = source.buffer.duration;
      return out.stream;
    };
  }, wav);
  await upload(request);
  await start(page, [1, 2]);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByRole("button", { name: "Ho finito" })).toBeVisible();
  // Il microfono finto parte dopo il tocco: si aspetta che la traccia sia stata decodificata.
  await page.waitForFunction(() => (window as unknown as { __seconds?: number }).__seconds !== undefined);
  const seconds = await page.evaluate(() => (window as unknown as { __seconds: number }).__seconds);
  await page.waitForTimeout((seconds + 1) * 1000);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-review").getByTestId("oral-text").first()).toBeVisible({ timeout: 120_000 });
  console.log("trascritto:", await page.getByTestId("oral-review").getByTestId("oral-text").allInnerTexts());
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await feedback(page, 4);
  console.log("riscontro:", await page.getByTestId("oral-feedback").innerText());
  await expect(page.getByTestId("oral-feedback").locator("button.primary")).toHaveCount(1);
});
