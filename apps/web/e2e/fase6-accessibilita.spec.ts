import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { email, PASSWORD, resetHousehold, setFault, shotsDir, token } from "./helpers";

// Fase 6 · B21 (RN01): le stesse verifiche su tutte le schermate, in orizzontale e in verticale.
// - axe WCAG 2.1 A e AA senza violazioni;
// - testo al 200% senza scorrimento orizzontale;
// - focus visibile su ogni elemento raggiunto con Tab;
// - bersagli tattili di almeno 44 px;
// - nessuno stato espresso solo col colore (testo accanto a ogni stato, errori collegati al campo);
// - schermata anche in scala di grigi, come evidenza per la revisione a occhio.
// VoiceOver e Safari reale restano manuali: docs/Checklist_VoiceOver.md.

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATERIALS = path.resolve(HERE, "..", "..", "..", "synthetic", "materials");
const DAY = "2026-12-17"; // giovedì
const EX1 = "Forza e massa: trova l'accelerazione";
const SCHEDA = "Scheda sintetica · Dinamica (pp. 125–126)";

const VIEWPORTS = [
  { name: "orizzontale", width: 1024, height: 768 },
  { name: "verticale", width: 768, height: 1024 },
];

test.beforeEach(() => {
  setFault(null);
  resetHousehold("fam-1", true);
});

const key = () => `e2e-${Math.random().toString(36).slice(2)}-${Date.now()}`;

/** Elementi che mostrano uno stato: ognuno deve avere un testo, non solo un colore o un bordo. */
const STATE_SELECTORS = [
  ".status-word", ".plan-block", ".plan-state", ".paused", ".conflict", ".similar", ".badge", ".offline-banner",
  ".curated-fallback", ".notice", ".issue", ".error", "[data-testid=status-line]", "[data-testid=source]",
];

interface Problems { overflow: number; focus: string[]; reached: number; targets: string[]; colorOnly: string[] }

async function inspect(page: Page): Promise<Problems> {
  // Testo al 200%: nessun contenuto tagliato in orizzontale (RN01).
  const style = await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
  await page.waitForTimeout(50);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  await style.evaluate((el) => (el as HTMLElement).remove());
  await page.waitForTimeout(50);

  // Focus visibile: si percorre la pagina con Tab, ogni elemento raggiunto ha un contorno.
  // Si parte dal titolo della pagina: in WebKit, dopo un clic su un pulsante (che Safari non mette a fuoco) il Tab
  // riparte da quel pulsante ed esce dal documento senza rientrare.
  await page.evaluate(() => {
    (document.activeElement as HTMLElement | null)?.blur();
    document.getElementById("page-title")?.focus();
  });
  const focus: string[] = [];
  const seen = new Set<string>();
  let outside = 0;
  let last = "";
  for (let i = 0; i < 120; i++) {
    await page.keyboard.press("Tab");
    const r = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      const s = getComputedStyle(el);
      const outline = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 2;
      const id = `${el.tagName.toLowerCase()}#${el.id}|${(el.getAttribute("aria-label") ?? el.textContent ?? "")
        .trim().slice(0, 40)}`;
      return { id, ok: outline || s.boxShadow !== "none" };
    });
    if (!r) {
      // Fuori dal documento: il Tab successivo riparte dal primo elemento.
      if (++outside > 2) break;
      continue;
    }
    if (r.id === last) continue; // campi data e ora: il Tab passa tra giorno, mese e anno dello stesso campo
    last = r.id;
    if (seen.has(r.id)) break; // giro completo
    seen.add(r.id);
    if (!r.ok) focus.push(r.id);
  }

  const { targets, colorOnly } = await page.evaluate((selectors) => {
    const visible = (el: Element) => {
      const b = el.getBoundingClientRect();
      return b.width > 0 && b.height > 0 && getComputedStyle(el).visibility !== "hidden";
    };
    const name = (el: Element) => `${el.tagName.toLowerCase()}.${(el.className || "").toString().split(" ")[0]}|${
      (el.textContent ?? "").trim().slice(0, 40)}`;
    // Bersagli tattili: almeno 44 px di altezza (Guida, Apple HIG).
    const targets: string[] = [];
    for (const el of document.querySelectorAll("button, select, summary, input:not([type=checkbox]):not([type=radio]):not([type=file]), a.button-link")) {
      if (!visible(el) || el.closest(".sr-only")) continue;
      const h = el.getBoundingClientRect().height;
      if (h < 43.5) targets.push(`${name(el)} (${Math.round(h)} px)`);
    }
    // Caselle e pulsanti di opzione: il bersaglio è l'etichetta che li contiene.
    for (const el of document.querySelectorAll("input[type=checkbox], input[type=radio]")) {
      if (!visible(el)) continue;
      const label = el.closest("label");
      const h = (label ?? el).getBoundingClientRect().height;
      if (h < 43.5) targets.push(`${name(label ?? el)} (${Math.round(h)} px)`);
    }
    // Stato senza colori: un testo accanto a ogni stato; ogni campo non valido ha il suo messaggio.
    const colorOnly: string[] = [];
    for (const el of document.querySelectorAll(selectors.join(","))) {
      if (!visible(el)) continue;
      const text = (el as HTMLElement).innerText.trim() || el.getAttribute("aria-label") || "";
      if (!text) colorOnly.push(name(el));
    }
    for (const el of document.querySelectorAll("[aria-invalid=true]")) {
      const ids = (el.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean);
      const said = ids.map((id) => document.getElementById(id)?.textContent?.trim() ?? "").join("");
      if (!said) colorOnly.push(`${name(el)} non valido senza messaggio`);
    }
    return { targets, colorOnly };
  }, STATE_SELECTORS);
  return { overflow, focus, reached: seen.size, targets, colorOnly };
}

async function check(page: Page, vp: string, screen: string): Promise<void> {
  const results = await new AxeBuilder({ page: page as never }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  const violations = results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  await page.screenshot({ path: `${shotsDir}/b21-${screen}-${vp}.png`, fullPage: true });
  // Scala di grigi: evidenza per la revisione a occhio dello stato senza colori.
  const gray = await page.addStyleTag({ content: "html { filter: grayscale(1); }" });
  await page.screenshot({ path: `${shotsDir}/b21-${screen}-${vp}-grigi.png`, fullPage: true });
  await gray.evaluate((el) => (el as HTMLElement).remove());
  const p = await inspect(page);
  expect.soft(violations, `axe · ${screen} · ${vp}`).toEqual([]);
  expect.soft(p.overflow, `200% · ${screen} · ${vp}`).toBeLessThanOrEqual(0);
  expect.soft(p.focus, `focus visibile · ${screen} · ${vp}`).toEqual([]);
  expect.soft(p.reached, `Tab raggiunge i controlli · ${screen} · ${vp}`).toBeGreaterThanOrEqual(3);
  expect.soft(p.targets, `bersagli 44 px · ${screen} · ${vp}`).toEqual([]);
  expect.soft(p.colorOnly, `stato senza colori · ${screen} · ${vp}`).toEqual([]);
}

async function tab(page: Page, name: string, heading = name): Promise<void> {
  await page.getByRole("button", { name, exact: true }).press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeFocused();
}

/** Disponibilità del giovedì, due attività confermate e un piano accettato (come B17). */
async function setupPlan(request: APIRequestContext): Promise<void> {
  const h = await token(request);
  const me = await (await request.get("/v1/me", { headers: h })).json();
  const pid = me.profiles[0].id;
  const av = await (await request.get(`/v1/profiles/${pid}/availability`, { headers: h })).json();
  await request.put(`/v1/profiles/${pid}/availability`, {
    headers: { ...h, "If-Match": String(av.version) },
    data: { slots: [{ weekday: 4, start: "15:00", end: "16:30", kind: "AVAILABLE" }] },
  });
  const ids: string[] = [];
  for (const subject of ["Fisica", "Storia"]) {
    const d = await (await request.post("/v1/drafts", {
      headers: { ...h, "Idempotency-Key": key() },
      data: { fields: { kind: "STUDY", subject, title: `${subject} di oggi`, due: { kind: "NONE" } } },
    })).json();
    const c = await (await request.post(`/v1/drafts/${d.id}/confirm`, {
      headers: { ...h, "Idempotency-Key": key(), "If-Match": String(d.version) },
    })).json();
    ids.push(c.commitment.id);
  }
  const plan = await (await request.post(`/v1/profiles/${pid}/plans/${DAY}/proposals`, {
    headers: { ...h, "Idempotency-Key": key() },
    data: { items: ids.map((id) => ({ commitmentId: id, minutes: 25, splittable: false })), order: "AS_GIVEN" },
  })).json();
  expect((await request.post(`/v1/plans/${plan.id}/accept`, { headers: { ...h, "Idempotency-Key": key() } }))
    .status()).toBe(200);
}

for (const vp of VIEWPORTS) {
  test(`B21 · RN01 su tutte le schermate, ${vp.name} ${vp.width}×${vp.height}`, async ({ page, request }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width: vp.width, height: vp.height });

    // Accesso, con un errore visibile e collegato al campo.
    await page.goto("/");
    await page.evaluate(() => {
      sessionStorage.clear();
      localStorage.clear();
    });
    await page.goto("/");
    await page.getByLabel("Email").fill(email("profilo-a"));
    await page.getByLabel("Password").fill("password-sbagliata");
    await page.getByRole("button", { name: "Accedi" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await check(page, vp.name, "accesso");
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Accedi" }).click();
    await page.getByRole("button", { name: "Aggiungi", exact: true }).click();
    await expect(page.getByRole("button", { name: "Apri esempio" })).toBeEnabled();
    await setupPlan(request);

    // Importa: esempio A assistito con le bozze accanto all'originale.
    await page.getByLabel("Assistita").check();
    await page.getByRole("button", { name: "Apri esempio" }).press("Enter");
    await expect(page.getByTestId("draft-0")).toBeVisible({ timeout: 20_000 });
    await check(page, vp.name, "importa");

    await tab(page, "Agenda");
    await expect(page.getByText("Fisica di oggi").first()).toBeVisible();
    await check(page, vp.name, "agenda");

    await tab(page, "Profilo");
    await check(page, vp.name, "profilo");

    await tab(page, "Oggi");
    await page.getByLabel("Giorno").fill(DAY);
    await expect(page.getByTestId("active-blocks")).toBeVisible();
    await check(page, vp.name, "oggi");

    await tab(page, "Materiali");
    await page.getByLabel(/File PNG, JPEG o PDF/).setInputFiles(path.join(MATERIALS, "scheda-dinamica.pdf"));
    await expect(page.getByTestId("source").filter({ hasText: SCHEDA })).toContainText("pagine stampate 125–126");
    await check(page, vp.name, "materiali");

    await tab(page, "Studio");
    await check(page, vp.name, "studio-elenco");
    await page.getByRole("button", { name: `Inizia: ${EX1}` }).press("Enter");
    await expect(page.getByRole("heading", { name: "Trova i dati" })).toBeFocused();
    await page.getByRole("button", { name: "Mi sono bloccato" }).press("Enter");
    await page.getByRole("group", { name: /Che aiuto vuoi/ }).getByRole("button", { name: "Indizio", exact: true })
      .press("Enter");
    await expect(page.getByTestId("help").getByRole("heading")).toBeFocused();
    await check(page, vp.name, "studio-passaggio");
    await page.getByRole("button", { name: "Pausa" }).press("Enter");
    await expect(page.getByRole("button", { name: "Riprendi" })).toBeFocused();
    await check(page, vp.name, "studio-pausa");
    await page.getByRole("button", { name: "Ho finito l'esercizio" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Riepilogo" })).toBeFocused();
    await page.getByRole("button", { name: "Mostra l'anteprima" }).press("Enter");
    await expect(page.getByRole("heading", { name: "Anteprima per la famiglia" })).toBeFocused();
    await check(page, vp.name, "riepilogo");
  });
}
