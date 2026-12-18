export type View = "import" | "agenda" | "today" | "study" | "sources" | "profile";

const VIEWS: { id: View; label: string }[] = [
  { id: "import", label: "Importa" },
  { id: "agenda", label: "Agenda" },
  { id: "today", label: "Oggi" },
  { id: "study", label: "Studio" },
  { id: "sources", label: "Materiali" },
  { id: "profile", label: "Profilo" },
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

export function Header({ household, alias, view, onView, onSignOut }: {
  household?: string;
  alias?: string;
  view?: View;
  onView?: (v: View) => void;
  onSignOut?: () => void;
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
      {onView && (
        <nav aria-label="Sezioni" className="tabs">
          {VIEWS.map((v) => (
            <button key={v.id} type="button" className="tab" aria-current={view === v.id ? "page" : undefined}
              onClick={() => onView(v.id)}>{v.label}</button>
          ))}
        </nav>
      )}
      {onSignOut && (
        <div className="profile">
          <span data-testid="who">{alias}{household && <span className="household"> · {household}</span>}</span>
          <button type="button" className="secondary" onClick={onSignOut}>Esci</button>
        </div>
      )}
    </header>
  );
}
