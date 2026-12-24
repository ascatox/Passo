import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { AvailabilitySlot, AvailabilityView, StudentProfile, TextSize } from "../api/types";
import { WEEKDAYS } from "../lib/italian";
import { DocumentsSettings } from "./DocumentsSettings";
import { OralSettings } from "./oral/OralSettings";
import { PinSettings } from "./PinSettings";
import { TranscriptionSettings } from "./TranscriptionSettings";
import { type ThemePref, setThemePref, themePref } from "../lib/theme";

const TEXT_SIZES: [TextSize, string][] = [["NORMAL", "Normale"], ["LARGE", "Grande"], ["XLARGE", "Molto grande"]];

interface Row extends AvailabilitySlot {
  key: number;
}

let rowKey = 0;
const toRow = (s: AvailabilitySlot): Row => ({ ...s, start: s.start.slice(0, 5), end: s.end.slice(0, 5), key: ++rowKey });

/** Profilo (B09, RF01): pseudonimo e preferenze, poi disponibilità settimanale ed eccezioni. */
export function ProfileScreen({ profile, onSaved }: { profile: StudentProfile; onSaved: (p: StudentProfile) => void }) {
  const [form, setForm] = useState(profile);
  const [prefMsg, setPrefMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [avail, setAvail] = useState<AvailabilityView | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [availMsg, setAvailMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [erased, setErased] = useState(0); // dopo «Elimina tutti i miei dati» anche la chiave non c'è più

  useEffect(() => setForm(profile), [profile]);
  useEffect(() => {
    api<AvailabilityView>(`/v1/profiles/${profile.id}/availability`).then((v) => {
      setAvail(v);
      setRows(v.slots.map(toRow));
    }).catch(() => setAvailMsg({ ok: false, text: "Non riesco a leggere la disponibilità." }));
  }, [profile.id]);

  async function savePrefs(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setPrefMsg(null);
    try {
      const p = await api<StudentProfile>(`/v1/profiles/${profile.id}`, {
        method: "PATCH", ifMatch: profile.version,
        body: {
          alias: form.alias, blockMinutes: form.blockMinutes, breakMinutes: form.breakMinutes,
          textSize: form.textSize, showTimer: form.showTimer, showProgress: form.showProgress,
        },
      });
      onSaved(p);
      setPrefMsg({ ok: true, text: "Preferenze salvate." });
    } catch (err) {
      const stale = err instanceof ApiError && err.problem.code === "VERSION_MISMATCH";
      setPrefMsg({ ok: false, text: stale ? "Il profilo è cambiato in un'altra scheda: ricarica la pagina."
        : "Controlla i valori: blocchi da 10 a 60 minuti, pause da 3 a 20, pseudonimo non vuoto." });
    } finally {
      setBusy(false);
    }
  }

  function update(key: number, patch: Partial<Row>) {
    setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
    setAvailMsg(null);
  }

  async function saveAvailability() {
    if (!avail || busy) return;
    setBusy(true);
    setAvailMsg(null);
    setRowErrors({});
    try {
      const v = await api<AvailabilityView>(`/v1/profiles/${profile.id}/availability`, {
        method: "PUT", ifMatch: avail.version,
        body: { slots: rows.map(({ key: _k, ...s }) => ({ ...s, weekday: s.onDate ? null : s.weekday, onDate: s.onDate || null })) },
      });
      setAvail(v);
      setRows(v.slots.map(toRow));
      setAvailMsg({ ok: true, text: "Disponibilità salvata." });
    } catch (err) {
      if (err instanceof ApiError && (err.problem.code === "AVAILABILITY_OVERLAP" || err.problem.code === "VALIDATION_FAILED")) {
        const overlap = err.problem.code === "AVAILABILITY_OVERLAP";
        const errs: Record<number, string> = {};
        const indexes = (err.problem.fields ?? []).concat(
          (err.problem as { errors?: { loc: (string | number)[] }[] }).errors?.map((e) => e.loc.slice(1).join(".")) ?? [],
        );
        indexes.forEach((f) => {
          const i = Number(f.split(".")[1]);
          if (rows[i]) errs[rows[i].key] = overlap ? "Si sovrappone a un'altra fascia dello stesso giorno."
            : "Controlla gli orari: inizio prima della fine, a passi di 5 minuti.";
        });
        setRowErrors(errs);
        setAvailMsg({ ok: false, text: "Alcune fasce non vanno bene. Correggile e salva di nuovo." });
      } else if (err instanceof ApiError && err.problem.code === "VERSION_MISMATCH") {
        setAvailMsg({ ok: false, text: "La disponibilità è cambiata in un'altra scheda: ricarica la pagina." });
      } else setAvailMsg({ ok: false, text: "Salvataggio non riuscito. Riprova." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="profile-screen">
      <h1 id="page-title" tabIndex={-1}>Profilo</h1>
      <p className="hint">Solo uno pseudonimo e le preferenze di studio. Niente nome reale, niente diagnosi.</p>

      <form className="card" onSubmit={savePrefs} aria-labelledby="prefs-title">
        <h2 id="prefs-title">Preferenze</h2>
        <div className="field">
          <label htmlFor="p-alias">Pseudonimo</label>
          <input id="p-alias" value={form.alias} maxLength={40} autoComplete="off"
            onChange={(e) => setForm({ ...form, alias: e.target.value })} />
        </div>
        <div className="row">
          <div className="field">
            <label htmlFor="p-block">Durata di un blocco (minuti)</label>
            <input id="p-block" type="number" inputMode="numeric" min={10} max={60} step={5} value={form.blockMinutes}
              onChange={(e) => setForm({ ...form, blockMinutes: Number(e.target.value) })} />
          </div>
          <div className="field">
            <label htmlFor="p-break">Pausa (minuti)</label>
            <input id="p-break" type="number" inputMode="numeric" min={3} max={20} value={form.breakMinutes}
              onChange={(e) => setForm({ ...form, breakMinutes: Number(e.target.value) })} />
          </div>
        </div>
        <fieldset className="field">
          <legend>Dimensione del testo</legend>
          {TEXT_SIZES.map(([value, label]) => (
            <label key={value} className="radio">
              <input type="radio" name="p-text" value={value} checked={form.textSize === value}
                onChange={() => setForm({ ...form, textSize: value })} />
              {label}
            </label>
          ))}
        </fieldset>
        <label className="check">
          <input type="checkbox" checked={form.showTimer} onChange={(e) => setForm({ ...form, showTimer: e.target.checked })} />
          Mostra il timer durante lo studio
        </label>
        <label className="check">
          <input type="checkbox" checked={form.showProgress}
            onChange={(e) => setForm({ ...form, showProgress: e.target.checked })} />
          Mostra l'avanzamento
        </label>
        {prefMsg && <p className={prefMsg.ok ? "notice" : "error"} role="status">{prefMsg.text}</p>}
        <div className="actions">
          <button type="submit" className="primary" disabled={busy}>Salva preferenze</button>
        </div>
      </form>

      <section className="card" aria-labelledby="avail-title">
        <h2 id="avail-title">Disponibilità</h2>
        <p className="hint">Quando c'è tempo per studiare. Nessuna fascia significa nessun tempo disponibile: Passo
          non ne presume. Le eccezioni valgono solo per una data.</p>
        {rows.length === 0 && <p data-testid="no-slots">Nessuna fascia impostata.</p>}
        <ul className="slots">
          {rows.map((r, i) => (
            <li key={r.key} className="slot" data-testid={`slot-${i}`}>
              <div className="field">
                <label htmlFor={`s${r.key}-when`}>Quando</label>
                <select id={`s${r.key}-when`} value={r.onDate != null ? "date" : String(r.weekday ?? 1)}
                  onChange={(e) => update(r.key, e.target.value === "date"
                    ? { onDate: new Date().toISOString().slice(0, 10), weekday: null }
                    : { weekday: Number(e.target.value), onDate: null })}>
                  {WEEKDAYS.map((d, n) => <option key={d} value={n + 1}>ogni {d}</option>)}
                  <option value="date">una data precisa</option>
                </select>
              </div>
              {r.onDate != null && (
                <div className="field">
                  <label htmlFor={`s${r.key}-date`}>Data</label>
                  <input id={`s${r.key}-date`} type="date" value={r.onDate}
                    onChange={(e) => update(r.key, { onDate: e.target.value })} />
                </div>
              )}
              <div className="field">
                <label htmlFor={`s${r.key}-start`}>Dalle</label>
                <input id={`s${r.key}-start`} type="time" step={300} value={r.start}
                  aria-invalid={!!rowErrors[r.key]} aria-describedby={`s${r.key}-err`}
                  onChange={(e) => update(r.key, { start: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor={`s${r.key}-end`}>Alle</label>
                <input id={`s${r.key}-end`} type="time" step={300} value={r.end}
                  aria-invalid={!!rowErrors[r.key]} aria-describedby={`s${r.key}-err`}
                  onChange={(e) => update(r.key, { end: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor={`s${r.key}-kind`}>Tipo</label>
                <select id={`s${r.key}-kind`} value={r.kind}
                  onChange={(e) => update(r.key, { kind: e.target.value as Row["kind"] })}>
                  <option value="AVAILABLE">disponibile</option>
                  <option value="UNAVAILABLE">non disponibile</option>
                </select>
              </div>
              <button type="button" className="link-button" onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}>
                Rimuovi<span className="sr-only"> la fascia {i + 1}</span>
              </button>
              {rowErrors[r.key] && <p className="error" id={`s${r.key}-err`}>{rowErrors[r.key]}</p>}
            </li>
          ))}
        </ul>
        <div className="actions">
          <button type="button" className="secondary"
            onClick={() => setRows((rs) => [...rs, toRow({ weekday: 1, start: "15:00", end: "17:00", kind: "AVAILABLE" })])}>
            Aggiungi fascia
          </button>
          <button type="button" className="primary" disabled={busy || !avail} onClick={saveAvailability}>
            Salva disponibilità
          </button>
        </div>
        {availMsg && <p className={availMsg.ok ? "notice" : "error"} role="status">{availMsg.text}</p>}
      </section>

      <AppearanceSettings />
      <PinSettings profile={profile} onSaved={onSaved} />
      <OralSettings profileId={profile.id} />
      <TranscriptionSettings key={erased} />
      <DocumentsSettings onErased={() => setErased((n) => n + 1)} />
    </main>
  );
}

const THEMES: [ThemePref, string][] = [["auto", "Automatico (come l'iPad)"], ["light", "Chiaro"], ["dark", "Scuro"]];

/** Aspetto (tema): vale per questo dispositivo e si applica subito, senza salvare. */
function AppearanceSettings() {
  const [theme, setTheme] = useState<ThemePref>(() => themePref());
  return (
    <section className="card" aria-labelledby="appearance-title">
      <h2 id="appearance-title">Aspetto</h2>
      <fieldset className="field">
        <legend>Tema</legend>
        {THEMES.map(([value, label]) => (
          <label key={value} className="radio">
            <input type="radio" name="p-theme" value={value} checked={theme === value}
              onChange={() => {
                setTheme(value);
                setThemePref(value);
              }} />
            {label}
          </label>
        ))}
      </fieldset>
      <p className="hint">Vale solo su questo dispositivo e si applica subito.</p>
    </section>
  );
}
