export const PROFILES = [
  { actor: "profilo-a", label: "Profilo A" },
  { actor: "profilo-b", label: "Profilo B" },
];

function Mark() {
  // Marchio a tre gradini
  return (
    <svg className="mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <rect width="32" height="32" rx="7" fill="#424BC0" />
      <path d="M7 24h6v-5h6v-5h6V9" fill="none" stroke="#F9F8F3" strokeWidth="3" strokeLinecap="round"
        strokeLinejoin="round" />
    </svg>
  );
}

export function Header({ actor, household, onActor }: {
  actor: string;
  household: string;
  onActor: (actor: string) => void;
}) {
  return (
    <header className="app-header">
      <div className="brand">
        <Mark />
        <span className="brand-name">Passo</span>
      </div>
      <p className="sim-banner" data-testid="sim-banner">
        <span aria-hidden="true">●</span> Ambiente di prova · Simulazione
      </p>
      <label className="profile">
        <span>Profilo</span>
        <select value={actor} onChange={(e) => onActor(e.target.value)}>
          {PROFILES.map((p) => (
            <option key={p.actor} value={p.actor}>{p.label}</option>
          ))}
        </select>
        {household && <span className="household">{household}</span>}
      </label>
    </header>
  );
}
