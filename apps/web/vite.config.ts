/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import basicSsl from "@vitejs/plugin-basic-ssl";

// In sviluppo il core è raggiunto tramite proxy sulla stessa origine (niente CORS).
// PASSO_HTTPS=1 (make ipad) serve l'interfaccia su HTTPS per Safari su iPad (S1-12).
const core = process.env.PASSO_CORE_URL ?? "http://127.0.0.1:8000";
const auth = process.env.PASSO_AUTH_URL ?? "http://127.0.0.1:9999";
const https = process.env.PASSO_HTTPS === "1";

export default defineConfig({
  plugins: [react(), ...(https ? [basicSsl({ name: "passo-local" })] : [])],
  server: {
    port: 5173,
    proxy: {
      "/v1": core,
      "/readyz": core,
      // Supabase Auth locale: /auth/v1/token -> GoTrue /token (come il gateway di Supabase)
      "/auth/v1": { target: auth, rewrite: (p) => p.replace(/^\/auth\/v1/, "") },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
