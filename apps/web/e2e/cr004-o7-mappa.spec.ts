import { expect, type Page, test } from "@playwright/test";
import { login, resetHousehold, setFault, setStt } from "./helpers";
import { AZIO, C1, check, confirmPoints, listened, openOral, pick, shots, upload, write } from "./oral-helpers";

// CR-004 O7 · mappa di ripasso. OR19: dopo la prova i collegamenti sono solo quelli sostenuti dalle fonti e ogni
// punto si apre su frase, pagina e risposta. OR20: tastiera, e «Mappa» ed «Elenco» dicono le stesse cose.
// OR21: la mappa consentita si usa prima di ripetere, resta scritta sulla prova e non è un aiuto.

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

const map = (page: Page) => page.getByTestId("oral-map");
const content = (page: Page) => page.getByTestId("oral-map-content");
const node = (page: Page, name: string) => content(page).getByRole("button", { name: new RegExp(name) });

test("OR19 · dopo la prova: punti, collegamenti sostenuti, frase, pagina, risposta e «Ripeti questo punto»", async ({ page, request }) => {
  await upload(request);
  await listened(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Vedi la mappa" }).click();
  await expect(map(page).getByRole("heading", { name: "La mappa" })).toBeFocused();
  await expect(page.getByRole("radio", { name: "Mappa" })).toBeChecked();
  await expect(content(page).getByRole("button", { name: /·/ })).toHaveCount(4);
  await expect(page.getByTestId("oral-map-links").getByRole("listitem")).toHaveText([
    "Il secondo triumvirato e La battaglia di Filippi: le frasi di entrambi nominano Ottaviano e Antonio.",
    "La battaglia di Azio e Il titolo di Augusto: le frasi di entrambi nominano Ottaviano.",
  ]);
  await expect(map(page).locator(".oral-map-arcs path")).toHaveCount(2);
  await expect(node(page, "La battaglia di Filippi")).toContainText("Non ne hai parlato");
  await expect(map(page)).not.toContainText(/voto|punteggio|%/i);
  await shots(page, "mappa");

  await node(page, "La battaglia di Azio").click();
  const detail = page.getByTestId("oral-map-detail");
  await expect(detail.getByRole("heading", { name: "La battaglia di Azio" })).toBeFocused();
  await expect(detail).toContainText("Nel 31 a.C. ad Azio le forze di Ottaviano sconfissero");
  await expect(detail).toContainText("Risposta 1");
  await expect(detail).toContainText("vinse contro Antonio e Cleopatra ad Azio");
  await shots(page, "mappa-punto");
  await detail.getByRole("button", { name: "Apri la pagina 2" }).click();
  await expect(page.locator("#viewer-title")).toBeVisible();
  await expect(page.locator("mark").filter({ hasText: "ad Azio" }).first()).toBeVisible();
  await page.getByRole("button", { name: /chiudi/i }).first().click();

  await node(page, "La battaglia di Filippi").click();
  await expect(detail).toContainText("Non ho una tua frase su questo punto.");
  await detail.getByRole("button", { name: "Ripeti questo punto" }).click();
  await expect(page.getByTestId("oral-question").getByRole("heading")).toContainText("Filippi");
});

test("OR19 · senza le frasi conservate non si disegna nessun collegamento", async ({ page, request }) => {
  await upload(request);
  await listened(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await page.getByRole("button", { name: "Salva e chiudi" }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByText("Prove concluse").click();
  await page.getByRole("button", { name: /Apri la prova: Storia/ }).click();
  await page.getByRole("button", { name: "Vedi la mappa" }).click();
  await expect(page.getByTestId("oral-map-no-links")).toBeVisible();
  await expect(map(page).locator(".oral-map-arcs path")).toHaveCount(0);
  await node(page, "La battaglia di Azio").click();
  await expect(page.getByTestId("oral-map-detail")).toContainText("La frase non è stata conservata.");
  await expect(page.getByTestId("oral-map-detail").getByRole("button", { name: "Ripeti questo punto" })).toHaveCount(0);
});

test("OR20 · con la tastiera, e «Mappa» ed «Elenco» hanno gli stessi contenuti e le stesse azioni", async ({ page, request }) => {
  await upload(request);
  await listened(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Vedi la mappa" }).click();

  // Ordine di tastiera: i punti nell'ordine della griglia.
  await page.getByRole("radio", { name: "Mappa" }).focus();
  const order: string[] = [];
  for (let i = 0; i < 4; i++) {
    await page.keyboard.press("Tab");
    order.push(await page.evaluate(() => document.activeElement?.querySelector("strong")?.textContent ?? ""));
  }
  expect(order).toEqual(["Il secondo triumvirato", "La battaglia di Filippi", "La battaglia di Azio", "Il titolo di Augusto"]);
  await page.keyboard.press("Enter");
  await expect(page.locator("#oral-map-detail-title")).toBeFocused();
  await page.getByRole("button", { name: "Chiudi il punto" }).focus();
  await page.keyboard.press("Enter");
  await expect(node(page, "Il titolo di Augusto")).toBeFocused();

  // Albero di accessibilità: uguale nelle due viste, con un punto chiuso e con ognuno aperto.
  const trees = async () => {
    const out = [await content(page).ariaSnapshot()];
    for (const name of order) {
      await node(page, name).click();
      await expect(page.locator("#oral-map-detail-title")).toHaveText(name);
      out.push(await content(page).ariaSnapshot());
      await page.getByRole("button", { name: "Chiudi il punto" }).click();
    }
    return out;
  };
  const drawn = await trees();
  await page.getByRole("radio", { name: "Elenco" }).check();
  await expect(map(page).locator(".oral-map-arcs")).toHaveCount(0);
  expect(await trees()).toEqual(drawn);

  // Testo al 200%: niente scorrimento orizzontale, in entrambe le viste.
  for (const [w, h] of [[390, 844], [810, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
    for (const view of ["Elenco", "Mappa"]) {
      await page.getByRole("radio", { name: view }).check();
      await node(page, "La battaglia di Azio").scrollIntoViewIfNeeded();
      await check(page, `mappa-testo200-${view}-${w}x${h}`);
    }
  }
  await page.evaluate(() => { document.documentElement.style.fontSize = ""; });
});

test("OR20 · su telefono si parte dall'elenco", async ({ page, request }) => {
  await upload(request);
  await page.setViewportSize({ width: 390, height: 844 });
  await listened(page, C1);
  await page.getByRole("button", { name: "Vedi la mappa" }).click();
  await expect(page.getByRole("radio", { name: "Elenco" })).toBeChecked();
  await expect(map(page).locator(".oral-map-arcs")).toHaveCount(0);
  await check(page, "mappa-telefono-elenco");
});

test("OR21 · mappa consentita: si guarda prima di ripetere, resta sulla prova e non è un aiuto", async ({ page, request }) => {
  await upload(request);
  await page.goto("/");
  await page.evaluate(() => { sessionStorage.clear(); localStorage.clear(); });
  await page.goto("/");
  await login(page);
  await page.getByRole("button", { name: "Profilo" }).click();
  const box = page.getByTestId("oral-settings");
  await expect(box).not.toContainText(/diagnosi|disturbo|DSA|PDP/i);
  await box.getByRole("checkbox", { name: "Posso usare una mappa mentre ripeto" }).check();
  await expect(box.getByRole("status")).toHaveText("Preferenza salvata.");
  await check(page, "preferenza-mappa");

  await openOral(page);
  await page.getByRole("radio", { name: /Aiutami a ripetere/ }).check();
  await pick(page);
  await expect(page.getByTestId("oral-map-tool")).toContainText("controlla e conferma i punti");
  await confirmPoints(page);
  await page.getByRole("button", { name: "Guarda la mappa prima di iniziare" }).click();
  await expect(map(page)).toHaveAttribute("data-kind", "tool");
  await expect(map(page).getByRole("button", { name: /Il secondo triumvirato|La battaglia|Punto/ })).toHaveCount(0);
  await expect(map(page)).not.toContainText(/sconfissero|formarono|Stato:/); // nessuna frase, nessuna soluzione
  await expect(map(page)).not.toContainText("Il titolo di Augusto");
  await expect(map(page)).toContainText("sono collegati.");
  await shots(page, "mappa-strumento");
  await page.getByRole("button", { name: "Ho guardato la mappa" }).click();
  await expect(page.getByTestId("oral-ready")).toBeVisible();

  await write(page, "Scrivo il testo a mano", `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  await expect(page.getByRole("heading", { name: "Com'è andata" })).toBeFocused();
  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  const azio = page.locator('[data-testid="oral-result"][data-concept="aug-azio"]');
  await expect(azio).toContainText("Con la mappa, che è tra i tuoi strumenti.");
  await expect(page.getByTestId("oral-results")).not.toContainText(/indizio|suggerimento|aiuto/i);
});
