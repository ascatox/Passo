import { useEffect, useState } from "react";
import { accessToken } from "../api/auth";
import type { Evidence } from "../api/types";
import { cropBox, cropStyle } from "../lib/crop";

interface PageImage {
  url: string;
  width: number;
  height: number;
}

// Una sola richiesta per pagina di fonte: l'immagine arriva dal core dopo il controllo di appartenenza
// (con il token), quindi non può essere un semplice <img src>. Restano in memoria solo per la scheda.
const pages = new Map<string, Promise<PageImage | null>>();

function loadPage(sourceId: string, page: number): Promise<PageImage | null> {
  const key = `${sourceId}#${page}`;
  let p = pages.get(key);
  if (!p) {
    p = (async () => {
      const token = await accessToken();
      const res = await fetch(`/v1/sources/${sourceId}/pages/${page}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) return null;
      const url = URL.createObjectURL(await res.blob());
      const size = await new Promise<{ width: number; height: number }>((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve({ width: img.naturalWidth, height: img.naturalHeight });
        img.onerror = reject;
        img.src = url;
      });
      return { url, ...size };
    })().catch(() => null);
    pages.set(key, p);
    p.then((v) => v === null && pages.delete(key));
  }
  return p;
}

/**
 * Ritaglio della citazione accanto al campo (B18, RF13): dal bbox allargato del 20%, oppure la pagina intera
 * se il riquadro manca. Il numero mostrato è quello della pagina nel file, non quello stampato.
 */
export function EvidenceCrop({ sourceId, evidence }: { sourceId: string; evidence: Evidence }) {
  const [page, setPage] = useState<PageImage | null>(null);
  const pageNo = evidence.page_index + 1;

  useEffect(() => {
    let alive = true;
    loadPage(sourceId, pageNo).then((p) => alive && setPage(p));
    return () => {
      alive = false;
    };
  }, [sourceId, pageNo]);

  if (!page) return null;
  const box = cropBox(evidence.bbox);
  const alt = box
    ? `Ritaglio dal documento, pagina ${pageNo} del file: «${evidence.quote}»`
    : `Pagina ${pageNo} del file intera: il punto esatto non è disponibile. Citazione: «${evidence.quote}»`;
  if (!box) {
    return (
      <figure className="evidence full" data-testid="evidence-crop">
        <img src={page.url} alt={alt} />
        <figcaption>Pagina {pageNo} del file</figcaption>
      </figure>
    );
  }
  const style = cropStyle(box, page.width, page.height);
  return (
    <figure className="evidence" data-testid="evidence-crop">
      <div className="crop" style={style.container}>
        <img src={page.url} alt={alt} style={style.image} />
      </div>
      <figcaption>Dal documento · pagina {pageNo} del file</figcaption>
    </figure>
  );
}
