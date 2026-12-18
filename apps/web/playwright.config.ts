import { defineConfig, devices } from "@playwright/test";

// I test e2e girano sullo stack locale avviato (make up && make migrate && make seed, oppure i servizi in sviluppo).
// WebKit di Playwright non equivale a Safari su iPad (L11): serve comunque una prova su dispositivo reale.
const baseURL = process.env.PASSO_E2E_BASE_URL ?? "http://localhost:5173";
const webkit = process.env.PASSO_E2E_WEBKIT === "1";

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: { baseURL, locale: "it-IT", timezoneId: "Europe/Rome", trace: "off", screenshot: "only-on-failure" },
  projects: [
    { name: "chromium-ipad-landscape", use: { ...devices["Desktop Chrome"], viewport: { width: 1024, height: 768 } } },
    ...(webkit ? [{ name: "webkit-ipad", use: { ...devices["iPad (gen 7) landscape"] } }] : []),
  ],
});
