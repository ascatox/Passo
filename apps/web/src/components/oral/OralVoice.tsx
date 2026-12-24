import { createContext, useContext, useState, useSyncExternalStore } from "react";
import { readAloud, setReadAloud, type Voice, type VoiceState } from "../../lib/oral/voice";

export const VoiceContext = createContext<Voice | null>(null);

const SILENT: VoiceState = { available: "no", speaking: null, heard: [], failed: false, mic: false };

export function useVoice(voice: Voice | null): VoiceState {
  return useSyncExternalStore(voice?.subscribe ?? (() => () => undefined), voice?.snapshot ?? (() => SILENT));
}

/** «Ascolta», «Ferma», «Riascolta». Il testo resta sempre scritto. Riascoltare non crea turni né aiuti. */
export function SpeakControls({ id, text, what }: { id: string; text: string; what: "la domanda" | "l'indizio" }) {
  const voice = useContext(VoiceContext);
  const state = useVoice(voice);
  if (!voice || state.available !== "yes") return null;
  const speaking = state.speaking === id;
  const label = speaking ? "Ferma" : state.heard.includes(id) ? "Riascolta" : "Ascolta";
  return (
    <button type="button" className="secondary small oral-speak" disabled={state.mic}
      aria-label={`${label} ${what}`} onClick={() => (speaking ? voice.stop() : voice.speak(id, text))}>{label}</button>
  );
}

/** Sotto la domanda: la preferenza, oppure una riga che dice perché la voce non c'è. */
export function VoiceChoice() {
  const voice = useContext(VoiceContext);
  const state = useVoice(voice);
  const [on, setOn] = useState(readAloud);
  if (!voice || state.available === "loading") return null;
  if (state.available === "no") {
    return <p className="hint" data-testid="oral-voice-off">Su questo dispositivo non c'è una voce italiana che funzioni
      senza rete: le domande restano scritte.</p>;
  }
  return (
    <div data-testid="oral-voice">
      {state.failed && <p className="hint" role="status">La voce non ha risposto: la domanda è scritta qui sopra.</p>}
      <label className="check">
        <input type="checkbox" checked={on} onChange={(e) => {
          setOn(e.target.checked);
          setReadAloud(e.target.checked);
          if (!e.target.checked) voice.stop();
        }} />
        <span>Leggi le domande ad alta voce</span>
      </label>
    </div>
  );
}
