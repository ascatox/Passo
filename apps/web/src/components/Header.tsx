export type View = "import" | "agenda" | "today" | "study" | "sources" | "profile";

/** Icone a tratto, decorative: il nome della sezione è sempre scritto accanto (niente stato solo grafico). */
function Icon({ view }: { view: View }) {
  const common = {
    width: 26, height: 26, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2,
    strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true, focusable: false,
    className: "nav-icon",
  };
  switch (view) {
    case "today":
      return (
        <svg {...common}><circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      );
    case "study":
      return <svg {...common}><path d="M4 19.5V5a2 2 0 0 1 2-2h14v16H6.5A2.5 2.5 0 0 0 4 21.5" /><path d="M8 7h8M8 11h6" /></svg>;
    case "agenda":
      return <svg {...common}><rect x="3" y="4" width="18" height="17" rx="3" /><path d="M3 9h18M8 2v4M16 2v4" /></svg>;
    case "sources":
      return <svg {...common}><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></svg>;
    case "import":
      return <svg {...common} strokeWidth={2.5}><path d="M12 5v14M5 12h14" /></svg>;
    default:
      return null;
  }
}

const MAIN: { id: View; label: string }[] = [
  { id: "today", label: "Oggi" },
  { id: "study", label: "Studio" },
  { id: "agenda", label: "Agenda" },
  { id: "sources", label: "Materiali" },
];

export function Mark() {
  // Marchio a tre gradini
  return (
    <svg className="mark" viewBox="0 0 512 512" aria-hidden="true" focusable="false">
      <rect width="512" height="512" rx="112" fill="#424BC0" />
      <path d="M112 392h96v-88h96v-88h96" fill="none" stroke="#F9F8F3" strokeWidth="44" strokeLinecap="round"
        strokeLinejoin="round" />
      <circle cx="400" cy="128" r="40" fill="#BCEDDA" />
    </svg>
  );
}

/** Barra laterale: sezioni con icona ed etichetta, «Aggiungi» (pannello, CR-001) e profilo. */
function initialOf(alias?: string): string {
  return (alias ?? "").trim().split(/\s+/).pop()?.charAt(0).toUpperCase() || "?";
}

export function Sidebar({ alias, view, onView, onAdd }: {
  alias?: string;
  view: View;
  onView: (v: View) => void;
  onAdd: (opener: HTMLElement) => void;
}) {
  const initial = initialOf(alias);
  const item = (v: View, label: string, icon: React.ReactNode, extra = "") => (
    <button key={v} type="button" className={`nav-item ${extra}`} aria-current={view === v ? "page" : undefined}
      onClick={() => onView(v)}>
      {icon}
      <span className="nav-label">{label}</span>
    </button>
  );
  return (
    <nav aria-label="Sezioni" className="sidebar">
      <div className="nav-main">
        {MAIN.map((v) => item(v.id, v.label, <Icon view={v.id} />))}
        <button type="button" className="nav-item add" aria-haspopup="dialog" data-testid="nav-add"
          aria-label="Aggiungi compiti, verifiche o materiali" onClick={(e) => onAdd(e.currentTarget)}>
          <span className="nav-add"><Icon view="import" /></span>
          <span className="nav-label" aria-hidden="true">Aggiungi</span>
        </button>
      </div>
      {item("profile", "Profilo", <span className="avatar" aria-hidden="true">{initial}</span>, "profile-item")}
    </nav>
  );
}

/** Riga in alto: ambiente di prova, chi è collegato, Esci. Marchio e nome sempre visibili in alto, su ogni schermo.
 *  Sul telefono qui c'è anche «Profilo» (nella barra laterale è nascosto): la barra in basso tiene solo le sezioni. */
export function Header({ household, alias, simulated = false, onSignOut, onProfile, profileCurrent = false }: {
  household?: string;
  alias?: string;
  onProfile?: () => void;
  profileCurrent?: boolean;
  /** Solo nelle famiglie di prova: la scritta «Ambiente di prova · Simulazione». */
  simulated?: boolean;
  onSignOut?: () => void;
}) {
  return (
    <header className="app-header">
      <div className="brand">
        <Mark />
        <span className="brand-name">Passo</span>
      </div>
      {simulated && (
        <p className="sim-banner" data-testid="sim-banner">
          <span aria-hidden="true">●</span> Ambiente di prova · Simulazione
        </p>
      )}
      {onSignOut && (
        <div className="profile">
          <span data-testid="who">{alias}{household && <span className="household"> · {household}</span>}</span>
          {onProfile && (
            <button type="button" className="header-profile" aria-current={profileCurrent ? "page" : undefined}
              onClick={onProfile}>
              <span className="avatar" aria-hidden="true">{initialOf(alias)}</span>
              <span className="nav-label">Profilo</span>
            </button>
          )}
          <button type="button" className="secondary small" onClick={onSignOut}>Esci</button>
        </div>
      )}
    </header>
  );
}
