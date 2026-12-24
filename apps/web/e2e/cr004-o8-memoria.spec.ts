import { expect, type Page, test } from "@playwright/test";
import { resetHousehold, setFault, setStt, token } from "./helpers";
import { check, dayOne, FILIPPI, reopen, shiftOral, shots, upload, write } from "./oral-helpers";

// CR-004 O8 · memoria e ripasso. OR22: il giorno dopo il ripasso veloce usa una domanda diversa e dice solo ciò che è
// documentato. OR23: un solo impegno in agenda, dopo conferma. OR24: condivisione con anteprima, revoca e scadenza.
// L'ultima prova è la demo completa, giorno 1 e giorno 2.

test.beforeEach(() => {
  setFault(null);
  setStt(null);
  resetHousehold("fam-1", true);
});

const PHRASE = "Ieri ti è servito un indizio. Oggi hai ricostruito la battaglia di Filippi da solo.";
const memory = (page: Page) => page.getByTestId("oral-memory");
const commitments = async (page: Page) => {
  const h = await token(page.request);
  return ((await (await page.request.get("/v1/commitments", { headers: h })).json()) as { title: string }[])
    .filter((c) => c.title.startsWith("Ripasso a voce"));
};

async function quickReview(page: Page): Promise<void> {
  await memory(page).getByRole("button", { name: "Ripasso veloce" }).click();
  const question = page.getByTestId("oral-question");
  const done = page.getByTestId("oral-quick-done");
  const asked: string[] = [];
  for (let i = 0; i < 3; i++) {
    await expect(question.or(done)).toBeVisible();
    if (await done.isVisible()) break;
    const text = (await question.getByRole("heading").textContent())!;
    expect(asked).not.toContain(text);
    asked.push(text);
    if (text.includes("Filippi")) {
      expect(text).toBe("Chi si affrontò a Filippi e con quale esito?"); // non la domanda di ieri
      await write(page, "Scrivo la risposta", FILIPPI);
      await expect(page.getByTestId("oral-memory-note")).toHaveText(PHRASE);
    } else {
      await question.getByRole("button", { name: "Salta" }).click(); // nessun errore: il punto resta aperto
    }
    await expect(page.getByRole("heading", { name: text })).toHaveCount(0);
  }
  await expect(done.getByRole("heading", { name: "Ripasso finito" })).toBeFocused();
}

test("OR22 · il giorno dopo: «Ripasso veloce», variante diversa e frase di progresso documentata", async ({ page, request }) => {
  await upload(request);
  await dayOne(page);
  await expect(memory(page)).toContainText("La battaglia di Filippi");
  await expect(memory(page)).toContainText("Dal ");
  await expect(memory(page).getByRole("button", { name: "Ripasso veloce" })).toHaveCount(0); // dal giorno dopo
  await shiftOral(1);
  await page.reload();
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await reopen(page);
  await expect(memory(page)).toContainText("Da oggi.");
  await shots(page, "da-rivedere");
  await quickReview(page);
  const done = page.getByTestId("oral-quick-done");
  await expect(done.getByTestId("oral-memory-note")).toHaveText(PHRASE);
  await expect(done).toContainText("resta aperto");
  await expect(done).not.toContainText(/voto|punteggio|%|errore/i);
  await shots(page, "ripasso-finito");
  await done.getByRole("button", { name: "Salva e chiudi" }).click();
  await expect(memory(page)).toBeVisible();
  await expect(memory(page)).toContainText("Mancava una parte.");
});

test("OR23 · «Metti un ripasso in agenda»: anteprima, annulla, conferma e un solo impegno", async ({ page, request }) => {
  await upload(request);
  await dayOne(page);
  const book = memory(page).getByRole("button", { name: "Metti un ripasso in agenda" });
  await book.click();
  const form = page.getByTestId("oral-booking-preview");
  await expect(form).toContainText("Storia");
  await expect(form).toContainText("Ripasso a voce:");
  await expect(form.getByLabel("Minuti")).toHaveValue("10");
  await shots(page, "agenda-anteprima");
  await form.getByRole("button", { name: "Annulla" }).click();
  expect(await commitments(page)).toHaveLength(0);
  await book.click();
  await form.getByRole("button", { name: "Conferma" }).click();
  await expect(page.getByTestId("oral-booked")).toContainText("Messo in agenda:");
  expect(await commitments(page)).toHaveLength(1);
  await page.reload();
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await reopen(page);
  await book.click();
  await expect(form).toContainText("C'è già un ripasso il");
  await form.getByRole("button", { name: "Conferma" }).click();
  await expect(page.getByTestId("oral-booked")).toContainText("Il ripasso c'era già:");
  expect(await commitments(page)).toHaveLength(1);
});

async function openPast(page: Page): Promise<void> {
  await page.getByText("Prove concluse").click();
  await page.getByRole("button", { name: /Apri la prova: Storia/ }).click();
}

test("OR24 · condivisione: anteprima, lettura, revoca; altra famiglia 404; con il PIN la prova è protetta", async ({ page, request }) => {
  await upload(request);
  await dayOne(page);
  await openPast(page);
  const box = page.getByTestId("oral-share-box");
  await box.getByRole("button", { name: "Prepara un riepilogo" }).click();
  await box.getByRole("button", { name: "Vedi l'anteprima" }).click();
  const preview = page.getByTestId("oral-share-preview");
  await expect(preview).toContainText("La battaglia di Azio");
  await expect(preview).not.toContainText(/sconfissero|secondo triumvirato\.|voto|%/);
  await shots(page, "condivisione-anteprima");
  await preview.getByRole("button", { name: "Condividi", exact: true }).click();
  const share = box.getByTestId("oral-share");
  await expect(share).toContainText("Per la famiglia, fino al");
  await share.getByRole("button", { name: "Mostra" }).click();
  await expect(share.getByTestId("oral-snapshot")).toContainText("La battaglia di Filippi");
  await shots(page, "condivisione-letta");
  await share.getByLabel("Giorni da oggi").fill("2");
  await share.getByRole("button", { name: "Cambia scadenza" }).click();
  await expect(share).toContainText("Scadenza cambiata.");

  const h = await token(request);
  const profile = ((await (await request.get("/v1/me", { headers: h })).json()) as { profiles: { id: string }[] }).profiles[0]!.id;
  const [open] = (await (await request.get(`/v1/profiles/${profile}/oral-shares`, { headers: h })).json()) as { id: string }[];
  const other = await token(request, "profilo-b");
  expect((await request.get(`/v1/oral/shares/${open!.id}`, { headers: other })).status()).toBe(404);

  await share.getByRole("button", { name: "Revoca" }).click();
  await expect(box.getByTestId("oral-share")).toHaveCount(0);
  const gone = await request.get(`/v1/oral/shares/${open!.id}`, { headers: h });
  expect(gone.status()).toBe(410);
  expect(await gone.text()).not.toContain("Filippi");

  // Con il PIN dello studente le prove salvate non si aprono senza scriverlo.
  expect((await request.put(`/v1/profiles/${profile}/pin`, { headers: h, data: { pin: "2468" } })).ok()).toBe(true);
  await page.reload();
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await reopen(page);
  await openPast(page);
  const gate = page.getByTestId("pin-gate");
  await expect(gate).toContainText("Le prove salvate");
  await expect(page.getByTestId("oral-past")).toHaveCount(0);
  await check(page, "condivisione-pin");
  await gate.getByLabel("PIN").fill("2468");
  await gate.getByRole("button", { name: "Apri" }).click();
  await expect(page.getByTestId("oral-past")).toBeVisible();
});

test("demo CR-004 · giorno 1 e giorno 2", async ({ page, request }) => {
  await upload(request);
  await dayOne(page); // ripete, confronta, domanda con indizio, chiude
  await shiftOral(1);
  await page.reload();
  await page.getByRole("button", { name: "Studio", exact: true }).click();
  await reopen(page);
  await quickReview(page);
  await page.getByTestId("oral-quick-done").getByRole("button", { name: "Salva e chiudi" }).click();
  await memory(page).getByRole("button", { name: /Metti un ripasso in agenda/ }).first().click();
  await page.getByTestId("oral-booking-preview").getByRole("button", { name: "Conferma" }).click();
  await expect(page.getByTestId("oral-booked")).toContainText("Messo in agenda:");
  await page.getByText("Prove concluse").click();
  await page.getByRole("button", { name: /Apri la prova: Storia/ }).first().click();
  const box = page.getByTestId("oral-share-box");
  await box.getByRole("button", { name: "Prepara un riepilogo" }).click();
  await box.getByRole("button", { name: "Vedi l'anteprima" }).click();
  await page.getByTestId("oral-share-preview").getByRole("button", { name: "Condividi", exact: true }).click();
  await expect(box.getByTestId("oral-share")).toBeVisible();
  await page.getByRole("button", { name: "Torna indietro" }).click();
  const shared = page.getByTestId("oral-shared");
  await shared.getByRole("button", { name: "Mostra" }).click();
  await expect(shared.getByTestId("oral-snapshot")).toBeVisible();
  await check(page, "demo-riepilogo");
});
