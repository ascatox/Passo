/**
 * Tema chiaro, scuro o automatico (come il sistema). È una preferenza del dispositivo, non del profilo:
 * resta in localStorage e non passa dal server. «Automatico» segue prefers-color-scheme anche mentre l'app è aperta.
 */
export type ThemePref = "auto" | "light" | "dark";

const KEY = "passo.theme";
const META_COLOR: Record<"light" | "dark", string> = { light: "#F4F3EE", dark: "#12172A" };
const query = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

export function themePref(): ThemePref {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "auto";
  } catch {
    return "auto";
  }
}

export function resolveTheme(pref: ThemePref, systemDark: boolean): "light" | "dark" {
  return pref === "auto" ? (systemDark ? "dark" : "light") : pref;
}

function apply(): void {
  const theme = resolveTheme(themePref(), query?.matches ?? false);
  const root = document.documentElement;
  root.dataset.theme = theme;
  root.style.colorScheme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", META_COLOR[theme]);
}

export function setThemePref(pref: ThemePref): void {
  try {
    if (pref === "auto") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, pref);
  } catch {
    // Archivio non disponibile (navigazione privata): vale solo per questa apertura.
  }
  apply();
}

/** All'avvio: applica il tema e segue i cambi del sistema quando la scelta è «Automatico». */
export function initTheme(): void {
  apply();
  query?.addEventListener("change", apply);
}
