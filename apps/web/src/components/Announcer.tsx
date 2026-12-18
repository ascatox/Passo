import { useEffect, useRef, useState } from "react";

/**
 * Regione aria-live che annuncia solo i cambi di stato, deduplicati (S1-13):
 * il polling ogni 1–2 s non produce annunci ripetuti.
 */
export function Announcer({ message }: { message: string }) {
  const last = useRef<string>("");
  const [text, setText] = useState("");
  useEffect(() => {
    if (message && message !== last.current) {
      last.current = message;
      setText(message);
    }
  }, [message]);
  return (
    <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
      {text}
    </div>
  );
}
