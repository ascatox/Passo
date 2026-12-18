import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { fresh, resetHousehold, setFault, shotsDir } from "./helpers";

// Fase 5 (B15, B16, B19): materiale sintetico caricato e verificato, indizio con fonte apribile, rifiuto senza
// evidenza con la Scheda Passo distinta, eliminazione che porta via anche le note derivate. Nessun documento vero:
// solo i file di synthetic/materials e un file finto creato qui.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIALS = path.resolve(HERE, "..", "..", "..", "synthetic", "materials");
const SCHEDA = "Scheda sintetica · Dinamica (pp. 125–126)";
const EX1 = "Forza e massa: trova l'accelerazione";
const QUOTE = "La forza si misura in newton (N).";

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

async function axe(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length}`);
}

async function go(page: Page, tab: string, heading: string): Promise<void> {
  await page.getByRole("button", { name: tab, exact: true }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
}

async function uploadScheda(page: Page): Promise<void> {
  await go(page, "Materiali", "Materiali");
  await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(path.join(MATERIALS, "scheda-dinamica.pdf"));
  await expect(page.getByTestId("source").filter({ hasText: SCHEDA })).toContainText("pagine stampate 125–126");
}

async function askHint(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Mi sono bloccato" }).press("Enter");
  await page.getByRole("group", { name: /Che aiuto vuoi/ }).getByRole("button", { name: /Indizio dal tuo materiale/ })
    .press("Enter");
  await expect(page.getByTestId("help").getByRole("heading", { name: /Indizio dal tuo materiale/ })).toBeVisible();
}

async function indexedDbDump(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const out: unknown[] = [];
    for (const info of await indexedDB.databases()) {
      if (!info.name) continue;
      const db = await new Promise<IDBDatabase>((ok, ko) => {
        const r = indexedDB.open(info.name!);
        r.onsuccess = () => ok(r.result);
        r.onerror = () => ko(r.error);
      });
      for (const name of [...db.objectStoreNames]) {
        const all = await new Promise<unknown[]>((ok) => {
          const r = db.transaction(name).objectStore(name).getAll();
          r.onsuccess = () => ok(r.result);
        });
        out.push(name, all);
      }
      db.close();
    }
    return JSON.stringify(out);
  });
}

test("B15 · file finto rifiutato, materiale sintetico verificato con pagine stampate", async ({ page }) => {
  await fresh(page);
  await go(page, "Materiali", "Materiali");
  // Un file finto con estensione PDF: non è nel catalogo sintetico, nessun oggetto creato.
  await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles({
    name: "compito.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\nnon un vero pdf\n%%EOF"),
  });
  await expect(page.getByRole("alert")).toContainText("non è tra i materiali di prova");
  await expect(page.getByText("Nessun materiale caricato.")).toBeVisible();

  await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(path.join(MATERIALS, "scheda-dinamica.pdf"));
  const card = page.getByTestId("source").filter({ hasText: SCHEDA });
  await expect(card).toContainText("2 pagine · pagine stampate 125–126");
  await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(path.join(MATERIALS, "pagina-127.png"));
  await expect(page.getByTestId("source").filter({ hasText: "p. 127" }))
    .toContainText("immagine senza testo: non si può cercare");

  await card.getByRole("button", { name: "Apri p. 125" }).press("Enter");
  await expect(page.getByTestId("viewer")).toContainText("pagina 1 del file, pagina stampata 125");
  await expect(page.getByTestId("page-text")).toContainText(QUOTE);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b15-materiali.png`, fullPage: true });
});

test("B16 · indizio con citazione apribile, rifiuto senza fonte; B19 · eliminazione e note derivate", async ({ page }) => {
  await fresh(page);
  await uploadScheda(page);

  await go(page, "Studio", "Studio");
  await page.getByRole("button", { name: `Inizia: ${EX1}` }).press("Enter");
  await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeFocused();

  // Senza materiali scelti: nessun indizio inventato, la Scheda Passo è etichettata a parte.
  await askHint(page);
  await expect(page.getByTestId("ai-refusal")).toContainText("non ti propongo un indizio inventato");
  await expect(page.getByTestId("ai-refusal")).toContainText("non hai scelto materiali");
  await expect(page.getByTestId("curated-fallback")).toContainText("Scheda Passo, non dal tuo libro");

  // Con la scheda scelta: indizio con citazione e pagina stampata.
  await page.getByTestId("session-sources").locator("summary").click();
  const box = page.getByRole("checkbox", { name: new RegExp(SCHEDA.slice(0, 20)) });
  await box.click(); // stato controllato dal server: si aggiorna dopo la risposta
  await expect(box).toBeChecked();
  await expect(page.getByTestId("session-sources")).toContainText("1 scelto");
  await askHint(page);
  await expect(page.getByTestId("ai-text")).toContainText("unità");
  const citation = page.getByTestId("citation").first();
  await expect(citation).toContainText(QUOTE);
  await expect(citation).toContainText("pagina stampata 125");
  await expect(page.locator("main")).not.toContainText("4 m/s");
  await citation.getByRole("button", { name: "Apri la pagina" }).press("Enter");
  await expect(page.getByTestId("viewer").locator("mark")).toHaveText(QUOTE);
  expect(await axe(page)).toEqual([]);
  await page.screenshot({ path: `${shotsDir}/b16-indizio-con-fonte.png`, fullPage: true });

  await page.getByRole("button", { name: "Salva nelle note" }).press("Enter");
  await expect(page.getByTestId("derived-notes")).toContainText(QUOTE);

  // Eliminazione: anteprima dell'impatto, poi niente resta, nemmeno la nota derivata.
  await go(page, "Materiali", "Materiali");
  await page.getByRole("button", { name: `Elimina ${SCHEDA}` }).press("Enter");
  const impact = page.getByTestId("impact");
  await expect(impact.getByRole("heading")).toBeFocused();
  await expect(impact).toContainText("1 nota salvata da un indizio");
  await expect(impact).toContainText("1 indizio");
  expect(await axe(page)).toEqual([]);
  await impact.getByRole("button", { name: "Elimina definitivamente" }).press("Enter");
  await expect(page.getByText("Nessun materiale caricato.")).toBeVisible();

  // Uscire dalla scheda Studio mette in pausa (Fase 4): si riprende sullo stesso passaggio.
  await go(page, "Studio", "Studio");
  await expect(page.getByTestId("paused")).toBeVisible();
  await page.getByRole("button", { name: "Riprendi" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeVisible();
  await expect(page.getByTestId("derived-notes")).toHaveCount(0);
  await expect(page.getByTestId("session-sources")).toContainText("nessuno scelto");
  const dump = await indexedDbDump(page);
  expect(dump).not.toContain(QUOTE); // la citazione (la Scheda Passo ha una frase simile, in minuscolo)
  expect(dump).not.toContain("Il tuo materiale spiega"); // il testo dell'indizio
  expect(dump).not.toContain("CANARIO-FONTE");
});
