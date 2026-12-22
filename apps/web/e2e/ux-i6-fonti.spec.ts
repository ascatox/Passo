import { expect, type Page, type Route, test } from "@playwright/test";
import { login, resetHousehold, shotsDir } from "./helpers";

// Piano UX I6 · acquisizione da fonti diverse (CR-001 AT07, AT14, AT06 nel pannello). FORNITORE SIMULATO e
// DETTATURA SIMULATA: le risposte del server e il riconoscimento vocale sono preparati qui, nessun servizio esterno.
// La logica lato server (collegamento, conflitto di date) è provata in tests/integration/test_capture.py.

test.use({ serviceWorkers: "block" });
test.beforeEach(() => resetHousehold("fam-1", true));

const panel = (page: Page) => page.getByRole("dialog", { name: "Aggiungi" });
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP4z8CAFWEXHbQSACj/P8Fu7N9hAAAAAElFTkSuQmCC",
  "base64");

async function open(page: Page, dictation?: { transcript?: string; error?: string }): Promise<void> {
  await page.addInitScript((arg) => {
    if (!arg) return;
    const d = arg;
    class FakeRecognition {
      lang = ""; continuous = false; interimResults = false;
      onresult: ((e: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      onerror: ((e: unknown) => void) | null = null;
      start() {
        setTimeout(() => {
          if (d.error) { this.onerror?.({ error: d.error }); this.onend?.(); return; }
          this.onresult?.({ results: [Object.assign([{ transcript: d.transcript }], { isFinal: true })] });
          this.onend?.();
        }, 50);
      }
      stop() { this.onend?.(); }
    }
    const w = window as unknown as { SpeechRecognition: unknown; webkitSpeechRecognition: unknown };
    w.SpeechRecognition = FakeRecognition; // Chromium recente ha anche il nome senza prefisso
    w.webkitSpeechRecognition = FakeRecognition;
  }, dictation ?? null);
  await page.route("**/v1/features", (r) => r.fulfill({ json: { demo: false, capture: "LIVE" } }));
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByTestId("nav-add").click();
  await expect(panel(page).getByRole("button", { name: "Allega foto o PDF" })).toBeVisible();
}

function base(items: unknown[], extra: Record<string, unknown> = {}) {
  return {
    id: "00000000-0000-4000-8000-0000000000c6", state: "REVIEW", revision: 2, referenceAt: "2026-12-14T14:30:00+01:00",
    items, question: null, questionsLeft: 0, notices: [],
    messages: [{ seq: 1, text: "", sentAt: "2026-12-14T14:30:00+01:00", status: "DONE", errorCode: null,
      attachments: [{ kind: "IMAGE", pages: null, status: "READ", errorCode: null }] }],
    selectedIds: [], outcome: null, appliedAt: null, updatedAt: "2026-12-14T14:30:00+01:00", ...extra,
  };
}

test("AT14: dettatura correggibile prima dell'invio, testo e allegato nello stesso invio", async ({ page }) => {
  await open(page, { transcript: "domani mate esercizi 4 e 5" });
  const p = panel(page);
  await p.getByRole("button", { name: "Detta" }).click();
  const field = p.getByLabel("Cosa devi fare per scuola?");
  await expect(field).toHaveValue("domani mate esercizi 4 e 5");
  await field.fill("domani mate esercizi 4 e 6"); // correzione prima dell'invio
  await p.getByTestId("capture-file-input").setInputFiles([{ name: "diario.png", mimeType: "image/png", buffer: PNG }]);
  let sent: { text?: string; attachments?: unknown[] } | null = null;
  await page.route("**/v1/captures", async (r: Route) => {
    if (r.request().method() !== "POST") return r.fallback();
    sent = r.request().postDataJSON();
    await r.fulfill({ status: 201, json: base([{
      id: "p1", action: "CREATE", state: "READY", kind: "HOMEWORK", oral: null, subject: "Matematica",
      title: "Esercizi 4 e 6", due: { kind: "KNOWN", date: "2026-12-15" }, pages: null, exercises: ["4", "6"],
      reasons: [], provenance: {}, quote: null, messageSeq: 1, target: null, duplicateOf: null, selected: true,
    }], { selectedIds: ["p1"] }) });
  });
  await p.getByRole("button", { name: "Organizza i compiti" }).click();
  await expect(p.getByTestId("capture-row")).toHaveCount(1);
  expect(sent!.text).toBe("domani mate esercizi 4 e 6");
  expect(sent!.attachments).toHaveLength(1);
});

test("AT14: microfono non permesso, resta l'alternativa scritta", async ({ page }) => {
  await open(page, { error: "not-allowed" });
  const p = panel(page);
  await p.getByRole("button", { name: "Detta" }).click();
  await expect(p.getByRole("alert")).toContainText("Il microfono non è permesso: scrivi il testo");
  await expect(p.getByRole("button", { name: "Detta" })).toBeVisible();
  await p.getByLabel("Cosa devi fare per scuola?").fill("domani storia");
  await expect(p.getByRole("button", { name: "Organizza i compiti" })).toBeEnabled();
});

test("AT07: pagine di studio, anteprima del collegamento non selezionata; Annulla non salva nulla", async ({ page }) => {
  await open(page);
  const p = panel(page);
  await p.getByTestId("capture-file-input").setInputFiles([{ name: "pagine.png", mimeType: "image/png", buffer: PNG }]);
  const link = {
    id: "p1", action: "LINK", state: "READY", kind: "EXAM", oral: null, subject: "Chimica", title: "Verifica sull'atomo",
    due: { kind: "KNOWN", date: "2026-12-17" }, pages: { from: 125, to: 148 }, exercises: null, reasons: [],
    provenance: {}, quote: null, messageSeq: 1, duplicateOf: null, selected: false,
    target: { type: "COMMITMENT", id: "00000000-0000-4000-8000-00000000e001", version: 1, kind: "EXAM",
      subject: "Chimica", title: "Verifica sull'atomo", due: { kind: "KNOWN", date: "2026-12-17" }, pages: null },
  };
  await page.route("**/v1/captures", (r: Route) => r.request().method() === "POST"
    ? r.fulfill({ status: 201, json: base([link]) }) : r.fallback());
  let cancelled = false;
  await page.route("**/v1/captures/*/cancel", (r: Route) => { cancelled = true; return r.fulfill({ json: base([link], { state: "CANCELLED" }) }); });
  let confirmed = false;
  await page.route("**/v1/captures/*/confirm", (r: Route) => { confirmed = true; return r.fulfill({ json: base([link]) }); });
  await p.getByRole("button", { name: "Organizza i compiti" }).click();
  await expect(p.getByTestId("capture-headline")).toHaveText("Sono pagine di studio, non compiti: le collego alla verifica?");
  const row = p.getByTestId("capture-row");
  await expect(row).toContainText("Collega pp. 125–148 a");
  await expect(row).toContainText("Prima: nessuna pagina · Dopo: pp. 125–148");
  await expect(row.getByRole("checkbox")).not.toBeChecked();
  await expect(p.getByRole("button", { name: "Correggi" })).toHaveCount(0);
  await row.getByRole("checkbox").check();
  await expect(p.getByRole("button", { name: "Collega le pagine" })).toBeVisible();
  await page.screenshot({ path: `${shotsDir}/i6-collega-pagine.png` });
  await p.getByRole("button", { name: "Annulla" }).click();
  expect(cancelled).toBe(true);
  expect(confirmed).toBe(false);
});
