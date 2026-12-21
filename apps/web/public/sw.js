/*
 * Service worker di Passo (B14). Tiene in cache solo l'app (HTML, JS, CSS, icona), così Studio si riapre
 * anche senza rete. Non tocca mai /v1 né /auth: dati, file degli utenti e token passano sempre dalla rete.
 * Contenuti curati e sessione in corso stanno in IndexedDB (src/lib/offline.ts).
 */
const CACHE = "passo-app-v2";
const SHELL = ["/", "/passo.svg", "/apple-touch-icon.png", "/manifest.webmanifest"];
const NEVER = /^\/(v1|auth|readyz)(\/|$)/;

async function precache() {
  const cache = await caches.open(CACHE);
  const res = await fetch("/", { cache: "no-store" });
  if (!res.ok) return;
  const html = await res.clone().text();
  await cache.put("/", res);
  const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map((m) => m[1]);
  await cache.addAll([...new Set([...SHELL.slice(1), ...assets])]);
}

self.addEventListener("install", (event) => {
  // API e accesso non passano mai dal service worker (Static Routing API, dove c'è): una richiesta keepalive
  // inviata alla chiusura della pagina arriva al core prima della pagina ricaricata, come senza service worker.
  if (event.addRoutes && typeof URLPattern !== "undefined") {
    event.addRoutes(["/v1/*", "/auth/*", "/readyz"].map((pathname) => ({
      condition: { urlPattern: new URLPattern({ pathname }) }, source: "network",
    })));
  }
  event.waitUntil(precache().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || NEVER.test(url.pathname)) return;
  if (req.mode === "navigate") {
    // Rete prima: l'app aggiornata quando c'è; altrimenti l'ultima versione salvata.
    event.respondWith((async () => {
      try {
        const res = await fetch(req);
        if (res.ok) (await caches.open(CACHE)).put("/", res.clone());
        return res;
      } catch {
        return (await caches.match("/")) ?? Response.error();
      }
    })());
    return;
  }
  if (url.pathname.startsWith("/assets/") || SHELL.includes(url.pathname)) {
    // File con hash nel nome: non cambiano, la cache basta.
    event.respondWith((async () => {
      const hit = await caches.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) (await caches.open(CACHE)).put(req, res.clone());
      return res;
    })());
  }
});
