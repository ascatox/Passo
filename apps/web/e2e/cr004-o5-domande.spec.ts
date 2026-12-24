import { expect, type Page, test } from "@playwright/test";
import { resetHousehold, setFault, setStt } from "./helpers";
import { AZIO, C1, confirmPoints, FILIPPI, listened, openOral, pick, shots, upload, write } from "./oral-helpers";

// CR-004 O5 · domande e indizi. OR13: con Filippi assente si chiede Filippi e la domanda dopo aspetta il testo
// confermato. OR14: indizio aperto, uso dichiarato, risposta giusta: completato con aiuto, l'omissione resta.
// OR15: si salta una domanda e si chiude, senza errori. In più: «Aiutami a ripetere» interviene solo su richiesta.

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

const question = (page: Page) => page.getByTestId("oral-question").getByRole("heading");
const block = (page: Page, name: string) => page.getByRole("region", { name });

async function interrogate(page: Page): Promise<void> {
  await openOral(page);
  await page.getByRole("radio", { name: /Interrogami/ }).check();
  await pick(page);
  await confirmPoints(page);
  await expect(page.getByTestId("oral-mode")).toContainText("Interrogami");
  await page.getByRole("button", { name: "Inizia l'interrogazione" }).click();
  await expect(question(page)).toHaveText("Raccontami quello che ricordi di Storia.");
  await expect(question(page)).toBeFocused();
}

test("OR13 · «Interrogami»: domanda aperta, poi Filippi, e la successiva solo dopo il testo confermato", async ({ page, request }) => {
  await upload(request);
  await interrogate(page);
  await expect(page.getByTestId("oral-hints")).toHaveCount(0);
  await write(page, "Scrivo la risposta", `${C1} ${AZIO}`);
  await expect(question(page)).toHaveText("Che cosa avvenne a Filippi?");
  await expect(page.getByTestId("oral-why")).toHaveText("Te lo chiedo perché non ne hai ancora parlato.");
  await shots(page, "interrogami-domanda");

  await page.getByRole("button", { name: "Scrivo la risposta" }).click();
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill(FILIPPI);
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await expect(page.getByTestId("oral-asked")).toHaveText("Domanda: Che cosa avvenne a Filippi?");
  await expect(page.getByTestId("oral-question")).toHaveCount(0); // si aspetta la conferma
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await expect(question(page)).toHaveText("Quale titolo ricevette Ottaviano, da chi e quando?");
  await page.getByRole("button", { name: "Basta così" }).click();
  await expect(block(page, "Hai spiegato bene")).toContainText("Prima volta: non ne hai parlato. Dopo: spiegato.");
  await expect(page.getByRole("button", { name: "Torna alla domanda" })).toBeVisible();
});

test("OR14 · demo giorno 1: domanda su Filippi, indizio usato, completato con aiuto", async ({ page, request }) => {
  await upload(request);
  await listened(page, `${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Prova una domanda" }).click();
  await expect(question(page)).toHaveText("Che cosa avvenne a Filippi?");
  await expect(page.getByTestId("oral-hint")).toHaveCount(0); // nessun indizio in anticipo
  await page.getByRole("button", { name: "Mi serve un indizio" }).click();
  await expect(page.getByTestId("oral-hint")).toContainText("Pensa a Bruto e Cassio.");
  await expect(page.getByTestId("oral-hint")).toHaveCount(1);
  await page.getByRole("radio", { name: "Sì, l'ho usato" }).check();
  await expect(page.getByRole("radio", { name: "Sì, l'ho usato" })).toBeChecked();
  await shots(page, "indizio");

  await write(page, "Scrivo la risposta", FILIPPI);
  await expect(page.getByRole("heading", { name: "Com'è andata" })).toBeFocused();
  const good = block(page, "Hai spiegato bene").locator('[data-concept="aug-filippi"]');
  await expect(good).toContainText("Prima volta: non ne hai parlato. Dopo: spiegato.");
  await expect(good).toContainText("Con un indizio.");
  await expect(block(page, "Da completare")).toContainText("Il titolo di Augusto: manca una parte.");
  await shots(page, "riscontro-con-aiuto");

  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  const filippi = page.locator('[data-testid="oral-result"][data-concept="aug-filippi"]');
  await expect(filippi).toHaveCount(2);
  await expect(filippi.first()).toContainText("Non ne hai parlato");
  await expect(filippi.last()).toContainText("Con un indizio.");
  await expect(filippi.last()).not.toContainText("Pensa a"); // le parole del tutor non sono tra le tue
  await page.getByRole("button", { name: "Torna al riscontro" }).click();
  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await page.getByRole("button", { name: "Salva e chiudi" }).click();
  await page.getByRole("button", { name: "Apri «Ripeti con Passo»" }).click();
  await page.getByText("Prove concluse").click();
  await page.getByRole("button", { name: /Apri la prova: Storia/ }).click();
  await expect(page.getByTestId("oral-outcome").filter({ hasText: "La battaglia di Filippi" })).toContainText("Con un indizio.");
});

test("OR15 · si salta una domanda e si chiude: nessun errore e non torna subito", async ({ page, request }) => {
  await upload(request);
  await interrogate(page);
  await write(page, "Scrivo la risposta", C1);
  await expect(question(page)).toHaveText("Che cosa avvenne a Filippi?");
  await page.getByRole("button", { name: "Salta" }).click();
  await expect(page.getByTestId("oral-question")).toBeVisible();
  await expect(question(page)).not.toContainText("Filippi");
  await expect(question(page)).toBeFocused();
  await page.getByRole("button", { name: "Basta così" }).click();
  await expect(page.getByTestId("oral-feedback")).not.toContainText(/sbagliat|errore|voto/i);
  await page.getByRole("button", { name: "Chiudi per oggi" }).click();
  await page.getByRole("button", { name: "Non conservare niente" }).click();
  await expect(page.getByTestId("oral")).toHaveCount(0);
});

test("«Aiutami a ripetere»: in silenzio finché non chiedi, e l'indizio conta solo per quel punto", async ({ page, request }) => {
  await upload(request);
  await openOral(page);
  await page.getByRole("radio", { name: /Aiutami a ripetere/ }).check();
  await shots(page, "modalita");
  await pick(page);
  await confirmPoints(page);
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await expect(page.getByTestId("oral-hint")).toHaveCount(0);
  await expect(page.getByTestId("oral-hints")).not.toContainText("Augusto"); // l'elenco non dice le risposte
  await page.getByRole("radio", { name: "La battaglia di Azio" }).check();
  await page.getByRole("button", { name: "Mi serve un indizio" }).click();
  await expect(page.getByTestId("oral-hint")).toContainText("Pensa allo scontro tra Ottaviano e Antonio.");
  await page.getByRole("radio", { name: "Sì, l'ho usato" }).check();
  await shots(page, "aiutami");
  await page.getByRole("textbox", { name: "Il tuo testo" }).fill(`${C1} ${AZIO}`);
  await page.getByRole("button", { name: "Rileggi e conferma" }).click();
  await page.getByRole("button", { name: "Conferma testo" }).click();
  await page.getByRole("button", { name: "Confronta con il materiale" }).click();
  await page.getByRole("button", { name: "Vedi il confronto" }).click();
  await expect(page.locator('[data-concept="aug-azio"]')).toContainText("Con un indizio.");
  await expect(page.locator('[data-concept="aug-triumvirato"]')).not.toContainText("indizio");
});

test("in «Ascoltami» non ci sono indizi", async ({ page, request }) => {
  await upload(request);
  await openOral(page);
  await expect(page.getByRole("radio", { name: /Ascoltami/ })).toBeChecked();
  await pick(page);
  await confirmPoints(page);
  await page.getByRole("button", { name: "Scrivo il testo a mano" }).click();
  await expect(page.getByTestId("oral-manual")).toBeVisible();
  await expect(page.getByTestId("oral-hints")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mi serve un indizio" })).toHaveCount(0);
});

test("«Aiutami a ripetere» a voce: l'indizio si chiede mentre registri, e la registrazione va avanti", async ({ page, request, browserName }) => {
  test.skip(browserName !== "chromium", "Il microfono finto di Playwright esiste solo in Chromium");
  setStt({ default: { text: AZIO, durationMs: 8000 } });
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
  await openOral(page);
  await page.getByRole("radio", { name: /Aiutami a ripetere/ }).check();
  await pick(page);
  await confirmPoints(page);
  await page.getByRole("button", { name: "Inizia a ripetere" }).click();
  await expect(page.getByRole("button", { name: "Ho finito" })).toBeVisible();
  await page.getByRole("radio", { name: "La battaglia di Azio" }).check();
  await page.getByRole("button", { name: "Mi serve un indizio" }).click();
  await expect(page.getByTestId("oral-hint")).toContainText("Pensa allo scontro");
  await expect(page.getByTestId("oral-record")).toHaveAttribute("data-state", "recording");
  await page.waitForTimeout(1200);
  await page.getByRole("button", { name: "Ho finito" }).click();
  await expect(page.getByTestId("oral-review").getByTestId("oral-text")).toContainText("Azio");
  await expect(page.getByTestId("oral-review").getByTestId("oral-text")).not.toContainText("Pensa allo scontro");
});
