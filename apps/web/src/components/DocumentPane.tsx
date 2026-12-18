import { useEffect, useState } from "react";
import type { CatalogItem } from "../api/types";

/**
 * Consegna originale. Sopra i 960 px sta nella colonna sinistra; sotto, è un pannello
 * richiudibile sopra la bozza, che conserva il punto della bozza aperta (Guida).
 * La trascrizione è dietro «Mostra testo del documento» e il suo uso viene registrato (S1-14).
 */
export function DocumentPane({ item, narrow, onTranscriptOpened }: {
  item: CatalogItem;
  narrow: boolean;
  onTranscriptOpened: () => void;
}) {
  const [open, setOpen] = useState(true);
  const [transcript, setTranscript] = useState<string | null>(null);
  const [showText, setShowText] = useState(false);

  useEffect(() => {
    setTranscript(null);
    setShowText(false);
  }, [item.caseId]);

  async function toggleText() {
    if (!showText && transcript === null) {
      const res = await fetch(item.transcriptUrl);
      setTranscript(res.ok ? await res.text() : "Trascrizione non disponibile.");
      onTranscriptOpened();
    }
    setShowText((v) => !v);
  }

  const body = (
    <div className="doc-body">
      <img
        src={item.imageUrl}
        alt={`Consegna originale, ${item.label}. Documento sintetico. Per leggerla come testo usa «Mostra testo del documento».`}
        className="doc-image"
      />
      <button type="button" className="link-button" aria-expanded={showText} onClick={toggleText}>
        {showText ? "Nascondi testo del documento" : "Mostra testo del documento"}
      </button>
      {showText && transcript !== null && <pre className="transcript" tabIndex={0}>{transcript}</pre>}
    </div>
  );

  if (!narrow) {
    return (
      <section className="doc-pane" aria-labelledby="doc-title">
        <h2 id="doc-title" className="pane-title">Consegna originale · {item.label}</h2>
        {body}
      </section>
    );
  }
  return (
    <details className="doc-pane narrow" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>{open ? "Nascondi la consegna originale" : "Torna alla consegna originale"} · {item.label}</summary>
      {body}
    </details>
  );
}
