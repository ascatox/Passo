import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, type Route, test } from "@playwright/test";
import { login, resetHousehold, shotsDir } from "./helpers";

// CR-002 I3.4 · foto, screenshot e PDF nel pannello «Aggiungi». FORNITORE SIMULATO: le risposte del server sono
// preparate qui (page.route), nessuna chiamata a un servizio AI e nessun dato reale. La lettura vera degli allegati
// dal lato server è provata in tests/integration/test_capture.py con lo stesso fornitore simulato.

test.use({ serviceWorkers: "block" });

test.beforeEach(() => {
  resetHousehold("fam-1", true);
});

const panel = (page: Page) => page.getByRole("dialog", { name: "Aggiungi" });

// PNG 8×8 sintetico, valido (il browser lo ridisegna in JPEG prima dell'invio).
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP4z8CAFWEXHbQSACj/P8Fu7N9hAAAAAElFTkSuQmCC",
  "base64");
const PDF = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "../../../synthetic/materials/scheda-dinamica.pdf"));

function item(id: string, subject: string, title: string, date: string, kind = "HOMEWORK") {
  return {
    id, action: "CREATE", state: "READY", kind, oral: null, subject, title, due: { kind: "KNOWN", date }, pages: null,
    exercises: null, reasons: [], provenance: {}, quote: null, messageSeq: 1, target: null, duplicateOf: null,
    selected: true,
  };
}

function view(status: "DONE" | "FAILED", attachments: { kind: string; status: string; errorCode?: string }[]) {
  const done = status === "DONE";
  const items = done ? [item("p1", "Matematica", "Esercizi 4 e 5 pag. 30", "2026-12-15"),
    item("p2", "Fisica", "Verifica sulla dinamica", "2026-12-18", "EXAM")] : [];
  return {
    id: "00000000-0000-4000-8000-0000000000c4", state: "REVIEW", revision: 2, referenceAt: "2026-12-14T14:30:00+01:00",
    items, question: null, questionsLeft: 0,
    notices: done ? ["Non riesco a leggere l'allegato 2: rifai la foto con più luce o scrivi i compiti."] : [],
    messages: [{ seq: 1, text: "", sentAt: "2026-12-14T14:30:00+01:00", status, errorCode: done ? null : "TIMEOUT",
      attachments: attachments.map((a) => ({ pages: null, errorCode: null, ...a })) }],
    selectedIds: items.map((i) => i.id), outcome: null, appliedAt: null, updatedAt: "2026-12-14T14:30:00+01:00",
  };
}

async function open(page: Page): Promise<void> {
  await page.route("**/v1/features", (r) => r.fulfill({ json: { demo: false, capture: "LIVE" } }));
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await expect(page.getByRole("heading", { level: 1, name: "Oggi" })).toBeVisible();
  await page.getByTestId("nav-add").click();
}

async function attach(page: Page, files: { name: string; mimeType: string; buffer: Buffer }[]): Promise<void> {
  await expect(panel(page).getByRole("button", { name: "Allega foto o PDF" })).toBeVisible();
  await panel(page).getByTestId("capture-file-input").setInputFiles(files);
}

test("IMP08 IMP09 IMP10: tre immagini e un PDF, anteprima, Rimuovi, invio esplicito, illeggibile segnalato", async ({ page }) => {
  await open(page);
  const p = panel(page);
  await expect(p.getByTestId("capture-external")).toContainText("servizio AI esterno");
  await attach(page, [
    { name: "diario.png", mimeType: "image/png", buffer: PNG },
    { name: "lavagna.png", mimeType: "image/png", buffer: PNG },
    { name: "registro.png", mimeType: "image/png", buffer: PNG },
    { name: "circolare.pdf", mimeType: "application/pdf", buffer: PDF },
    { name: "audio.m4a", mimeType: "audio/mp4", buffer: Buffer.from("x") },
  ]);
  const list = p.getByTestId("capture-files");
  await expect(list.getByRole("listitem")).toHaveCount(4);
  await expect(p.getByRole("alert")).toContainText("«audio.m4a» non è una foto né un PDF");
  await expect(p.getByTestId("capture-external")).toContainText("non vengono conservati");
  await expect(list.locator("img")).toHaveCount(3);
  await page.screenshot({ path: `${shotsDir}/cr002-allegati.png` });
  expect(await new AxeBuilder({ page: page as never }).include("[data-testid=capture-panel]")
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze().then((r) => r.violations.map((v) => v.id))).toEqual([]);

  await p.getByRole("button", { name: "Rimuovi lavagna.png" }).click();
  await expect(list.getByRole("listitem")).toHaveCount(3);

  let sent: { text?: string; attachments?: { mime: string; dataB64: string }[] } | null = null;
  await page.route("**/v1/captures", async (r: Route) => {
    if (r.request().method() !== "POST") return r.fallback();
    sent = r.request().postDataJSON();
    await r.fulfill({ status: 201, json: view("DONE", [
      { kind: "IMAGE", status: "READ" }, { kind: "IMAGE", status: "UNREADABLE" }, { kind: "PDF", status: "READ" }]) });
  });
  await p.getByRole("button", { name: "Organizza i compiti" }).click();
  await expect(p.getByTestId("capture-headline")).toBeVisible();
  expect(sent!.text).toBeUndefined();
  expect(sent!.attachments!.map((a) => a.mime)).toEqual(["image/jpeg", "image/jpeg", "application/pdf"]);
  expect(Buffer.from(sent!.attachments![0].dataB64, "base64").subarray(0, 3)).toEqual(Buffer.from([0xff, 0xd8, 0xff]));
  await expect(p.getByText("Non riesco a leggere l'allegato 2")).toBeVisible();
  await expect(p.getByRole("button", { name: "Conferma e aggiungi 2 attività" })).toBeVisible();
  await expect(p.getByTestId("capture-files")).toHaveCount(0);
  await p.getByText("Testo originale").click();
  await expect(p.locator(".capture-original")).toContainText("Allegati: 2 immagini e 1 PDF (n. 2: non si legge)");
  await page.screenshot({ path: `${shotsDir}/cr002-allegati-riepilogo.png` });
});

test("IMP14 con allegati: il fornitore non risponde, gli allegati restano e «Riprova» li rimanda", async ({ page }) => {
  await open(page);
  const p = panel(page);
  await attach(page, [{ name: "diario.png", mimeType: "image/png", buffer: PNG }]);
  let calls = 0;
  await page.route("**/v1/captures", async (r: Route) => {
    if (r.request().method() !== "POST") return r.fallback();
    calls += 1;
    await r.fulfill({ status: 201, json: view(calls === 1 ? "FAILED" : "DONE", [{ kind: "IMAGE", status: calls === 1 ? "SENT" : "READ" }]) });
  });
  await p.getByRole("button", { name: "Organizza i compiti" }).click();
  await expect(p.getByTestId("capture-failed")).toContainText("Testo e allegati non sono persi");
  await expect(p.getByTestId("capture-files").getByRole("listitem")).toHaveCount(1);
  await expect(p.getByTestId("capture-failed").getByRole("button", { name: "Salva come appunto" })).toHaveCount(0);
  let resent: { revision?: number; attachments?: unknown[] } | null = null;
  await page.route("**/v1/captures/*/messages", async (r: Route) => {
    resent = r.request().postDataJSON();
    await r.fulfill({ json: view("DONE", [{ kind: "IMAGE", status: "SENT" }, { kind: "IMAGE", status: "READ" }]) });
  });
  await attach(page, [{ name: "lavagna.png", mimeType: "image/png", buffer: PNG }]);
  await p.getByTestId("capture-failed").getByRole("button", { name: "Riprova" }).click();
  await expect(p.getByRole("button", { name: "Conferma e aggiungi 2 attività" })).toBeVisible();
  expect(resent!.attachments).toHaveLength(2);
  await expect(p.getByTestId("capture-files")).toHaveCount(0);
  // Il pannello si chiude e si riapre: un allegato aggiunto e non ancora inviato è ancora lì (IMP15).
  await attach(page, [{ name: "registro.png", mimeType: "image/png", buffer: PNG }]);
  await p.getByRole("button", { name: "Chiudi" }).first().click();
  await page.getByTestId("nav-add").click();
  await expect(panel(page).getByTestId("capture-files").getByRole("listitem")).toHaveCount(1);
});

test("Incollare un'immagine dagli appunti la aggiunge agli allegati", async ({ page }) => {
  await open(page);
  // Il pannello accetta allegati solo quando sa che il fornitore è attivo: si aspetta il pulsante.
  await expect(panel(page).getByRole("button", { name: "Allega foto o PDF" })).toBeVisible();
  const field = panel(page).getByLabel("Cosa devi fare per scuola?");
  await field.focus();
  await page.evaluate(async (b64) => {
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    const dt = new DataTransfer();
    dt.items.add(new File([bytes], "screenshot.png", { type: "image/png" }));
    const ev = new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true });
    document.getElementById("capture-text")!.dispatchEvent(ev);
  }, PNG.toString("base64"));
  await expect(panel(page).getByTestId("capture-files").getByRole("listitem")).toHaveCount(1);
  await expect(panel(page).getByRole("button", { name: "Rimuovi screenshot.png" })).toBeVisible();
});

test("Senza fornitore reale non si allega nulla e niente dettatura nella demo", async ({ page }) => {
  await page.route("**/v1/features", (r) => r.fulfill({ json: { demo: true, capture: "REPLAY" } }));
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByTestId("nav-add").click();
  await expect(panel(page).getByLabel("Cosa devi fare per scuola?")).toBeVisible();
  await expect(panel(page).getByRole("button", { name: "Allega foto o PDF" })).toHaveCount(0);
  await expect(panel(page).getByRole("button", { name: "Detta" })).toHaveCount(0);
});
