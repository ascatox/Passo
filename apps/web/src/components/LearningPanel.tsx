import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ExerciseSummary, LearningView, Skill } from "../api/types";
import { NextStep } from "./NextStep";
import { SkillHistoryPanel } from "./SkillHistoryPanel";

const STATUS: Record<Skill["status"], string> = { TO_TRY: "Da provare", OPENED: "Esercizio già aperto",
  ATTEMPTED: "Già provato" };

/**
 * «Cosa sto imparando» (CR-003 I7): competenze con l'esercizio che le allena e un obiettivo scelto dallo studente.
 * Facoltativo e chiuso all'inizio. Nessun voto né stima: solo se l'esercizio è già stato aperto. Niente in cache sul
 * dispositivo: con un altro profilo la vista riparte vuota.
 */
export function LearningPanel({ profileId, open, ready, current, onOpen, onAnnounce, onStart }: {
  profileId: string;
  open: boolean;
  /** Falso finché non si sa se c'è già una sessione aperta, o mentre se ne avvia una. */
  ready: boolean;
  /** Lavoro già aperto in Studio: uno solo alla volta. */
  current: { exerciseId: string; title: string } | null;
  onOpen: (open: boolean) => void;
  onAnnounce: (text: string) => void;
  onStart: (exercise: ExerciseSummary) => void;
}) {
  const [data, setData] = useState<LearningView | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const focusNext = useRef<string | null>(null);
  const request = useRef(0); // vale solo l'ultima richiesta: una lettura lenta non copre una scelta appena salvata

  const load = useCallback(async () => {
    const mine = ++request.current;
    setFailed(false);
    try {
      const v = await api<LearningView>(`/v1/profiles/${profileId}/learning`);
      if (mine === request.current) setData(v);
    } catch {
      if (mine === request.current) setFailed(true);
    }
  }, [profileId]);

  useEffect(() => void load(), [load, open]);

  useEffect(() => {
    const el = focusNext.current && document.getElementById(focusNext.current);
    if (!el) return;
    focusNext.current = null;
    el.focus();
  });

  async function save(skill: Skill | null) {
    const mine = ++request.current;
    setSaving(true);
    setError(null);
    try {
      const path = `/v1/profiles/${profileId}/learning/goal`;
      const v = await (skill ? api<LearningView>(path, { method: "PUT", body: { skillId: skill.id } })
        : api<LearningView>(path, { method: "DELETE" }));
      if (mine === request.current) setData(v);
      onAnnounce(skill ? `Obiettivo salvato: ${skill.title}.` : "Obiettivo tolto.");
      focusNext.current = skill ? `skill-${skill.id}` : "learning-title";
    } catch (err) {
      setError(err instanceof ApiError ? "Non sono riuscito a salvare l'obiettivo. Riprova."
        : "Per cambiare obiettivo serve la rete. Riprova quando torna.");
    } finally {
      setSaving(false);
    }
  }

  const goal = data?.skills.find((s) => s.id === data.goal?.skillId) ?? null;

  function close() {
    setError(null);
    onOpen(false);
    focusNext.current = "learning-open";
  }

  if (!open) {
    return (
      <div className="learning-bar">
        <button type="button" className="link-button" id="learning-open" onClick={() => {
          onOpen(true);
          focusNext.current = "learning-title";
        }}>Cosa sto imparando</button>
        {goal && <span className="hint" data-testid="goal-line">Obiettivo: {goal.title}</span>}
      </div>
    );
  }

  const withExercise = data?.skills.filter((s) => s.exercise) ?? [];
  const without = data?.skills.filter((s) => !s.exercise) ?? [];
  return (
    <section className="learning" aria-labelledby="learning-title" data-testid="learning">
      <button type="button" className="link-button" disabled={saving} onClick={close}>Torna a Studio</button>
      <h2 id="learning-title" tabIndex={-1}>Cosa sto imparando</h2>
      <p>Scegli una cosa su cui lavorare. Puoi cambiarla quando vuoi e non ci sono voti.</p>
      {error && <p className="notice" role="alert">{error}</p>}
      {failed && (
        <p className="notice" role="alert">Non riesco a leggere le competenze.{" "}
          <button type="button" className="link-button" onClick={() => void load()}>Riprova</button></p>
      )}
      {!data && !failed && <p role="status">Carico…</p>}
      {withExercise.some((s) => !s.reviewed) && (
        <p className="hint">«Sperimentale» vuol dire che un tutor non ha ancora rivisto l&apos;esercizio.</p>
      )}
      <ul className="exercise-list">
        {withExercise.map((s) => (
          <SkillCard key={s.id} profileId={profileId} skill={s} chosen={s.id === goal?.id} saving={saving} ready={ready} current={current}
            onChanged={() => void load()} onView={(v) => {
              request.current++;
              setData(v);
              focusNext.current = `next-${s.id}`;
            }}
            onChoose={() => void save(s)} onClear={() => void save(null)} onStart={onStart} onBack={close} />
        ))}
      </ul>
      {without.length > 0 && (
        <section aria-labelledby="learning-before">
          <h3 id="learning-before">Utili da sapere prima</h3>
          <p className="hint">Non sono obiettivi: le incontri come domande brevi, quando servono.</p>
          <ul>{without.map((s) => <li key={s.id}><strong>{s.title}.</strong> {s.description}</li>)}</ul>
        </section>
      )}
    </section>
  );
}

function SkillCard({ profileId, skill, chosen, saving, ready, current, onChoose, onClear, onStart, onBack,
  onChanged, onView }: {
  profileId: string;
  skill: Skill;
  chosen: boolean;
  saving: boolean;
  ready: boolean;
  current: { exerciseId: string; title: string } | null;
  onChoose: () => void;
  onClear: () => void;
  onStart: (exercise: ExerciseSummary) => void;
  onBack: () => void;
  onChanged: () => void;
  onView: (v: LearningView) => void;
}) {
  // Il prossimo passo prende il posto di «Inizia» per l'obiettivo e per ciò che è già stato provato.
  const next = !!skill.decision && (chosen || skill.status === "ATTEMPTED");
  const ex = skill.exercise!;
  return (
    <li className={`card exercise skill${chosen ? " chosen" : ""}`} data-testid={`card-${skill.id}`}>
      {chosen && <p className="skill-goal">Il tuo obiettivo</p>}
      <h3 id={`skill-${skill.id}`} tabIndex={-1}>{skill.title}</h3>
      <p className="skill-badges">
        <span className="badge">{STATUS[skill.status]}</span>
        {!skill.reviewed && <span className="badge plain">Sperimentale</span>}
      </p>
      <p>{skill.description}</p>
      <p className="hint">Esercizio di {skill.subject}: «{ex.title}», {ex.steps} passaggi.</p>
      {skill.prerequisites.length > 0 && (
        <p className="hint">Utile sapere prima: {skill.prerequisites.map((p) => p.title.toLowerCase()).join(", ")}.</p>
      )}
      {next && <NextStep key={skill.decision!.sessionId ?? ""} profileId={profileId} skill={skill} blocked={!ready || !!current} onStart={onStart} onChanged={onChanged}
        onView={onView} />}
      {skill.status === "ATTEMPTED" && <SkillHistoryPanel profileId={profileId} skill={skill} onChanged={onChanged} />}
      {!chosen ? (
        <button type="button" className="secondary" disabled={saving} onClick={onChoose}
          aria-label={`Scegli come obiettivo: ${skill.title}`}>Scegli come obiettivo</button>
      ) : (
        <div className="actions">
          {current ? (
            <>
              {current.exerciseId !== ex.id && (
                <p className="hint">Hai già «{current.title}» aperto. Finiscilo, poi inizia questo.</p>
              )}
              <button type="button" className="primary" disabled={saving} onClick={onBack}>
                {current.exerciseId === ex.id ? "Torna all'esercizio" : "Torna al lavoro aperto"}
              </button>
            </>
          ) : !next && (
            <button type="button" className="primary" disabled={!ready} onClick={() => onStart(ex)}
              aria-label={`Inizia: ${ex.title}`}>Inizia</button>
          )}
          <button type="button" className="link-button" disabled={saving} onClick={onClear}>Togli obiettivo</button>
        </div>
      )}
    </li>
  );
}
