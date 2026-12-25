import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { type AuthSession, currentSession, onSessionChange, signOut } from "./api/auth";
import { api, ApiError } from "./api/client";
import type { Me, StudentProfile } from "./api/types";
import { AgendaScreen } from "./components/AgendaScreen";
import { CapturePanel } from "./components/CapturePanel";
import { Header, Sidebar, type View } from "./components/Header";
import { HouseholdSetup } from "./components/HouseholdSetup";
import { ImportScreen } from "./components/ImportScreen";
import { LoginScreen } from "./components/LoginScreen";
import { ProfileScreen } from "./components/ProfileScreen";
import { SourcesScreen } from "./components/SourcesScreen";
import { prefetchContent, type StartContext, StudyScreen } from "./components/StudyScreen";
import type { OralEntry } from "./components/oral/OralPanel";
import { TodayScreen } from "./components/TodayScreen";
import { mayLeave, screenCovered } from "./lib/oral/guard";
import { isWaking, waitUntilReady } from "./lib/wake";

const VIEW_KEY = "passo.view";
const ME_KEY = "passo.me"; // ultima risposta di /v1/me, per aprire Studio senza rete (B14)

function applyTextSize(p: StudentProfile | undefined) {
  // RF01: dimensione del testo dal profilo, per tutta l'interfaccia.
  document.documentElement.dataset.textSize = p?.textSize ?? "NORMAL";
}

export function App() {
  const [session, setSession] = useState<AuthSession | null>(() => currentSession());
  const [me, setMe] = useState<Me | null>(null);
  const [problem, setProblem] = useState<"forbidden" | "missing" | "waking" | "unreachable" | null>(null);
  const [view, setView] = useState<View>(() => (sessionStorage.getItem(VIEW_KEY) as View | null) ?? "today");
  const [offline, setOffline] = useState(false);
  const [studyStart, setStudyStart] = useState<StartContext | null>(null);
  const [repeat, setRepeat] = useState<OralEntry | null>(null); // CR-004: «Ripeti» da Oggi
  // CR-001: «+ Aggiungi» apre un pannello sopra la schermata corrente; i vecchi link a Importa lo aprono.
  const [adding, setAdding] = useState(() => /^#(importa|import|aggiungi)$/.test(window.location.hash));
  const returnFocus = useRef(false);
  const opener = useRef<HTMLElement | null>(null);
  const [changes, setChanges] = useState(0); // dopo una conferma Oggi e Agenda si rileggono

  useEffect(() => {
    const onHash = () => {
      if (!/^#(importa|import|aggiungi)$/.test(window.location.hash)) return;
      screenCovered();
      setAdding(true);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => onSessionChange(setSession), []);

  const loadMe = useCallback(async (afterWake = false): Promise<void> => {
    setProblem(null);
    try {
      const m = await api<Me>("/v1/me");
      setMe(m);
      setOffline(false);
      sessionStorage.setItem(ME_KEY, JSON.stringify(m));
      applyTextSize(m.profiles[0]);
      void prefetchContent().catch(() => undefined); // esercizi curati in cache per lo studio offline
    } catch (err) {
      const cached = sessionStorage.getItem(ME_KEY);
      if (!(err instanceof ApiError) && cached) {
        // Senza rete: si entra con l'ultima famiglia nota; Studio funziona dalla cache del dispositivo.
        const m = JSON.parse(cached) as Me;
        setMe(m);
        setOffline(true);
        applyTextSize(m.profiles[0]);
        return;
      }
      setMe(null);
      if (err instanceof ApiError && err.problem.code === "HOUSEHOLD_MISSING") setProblem("missing");
      else if (err instanceof ApiError && err.status === 403) setProblem("forbidden");
      else if (err instanceof ApiError && err.status === 401) return;
      else if (!afterWake && isWaking(err instanceof ApiError ? err.status : undefined)) {
        // B25: il servizio si sta avviando (staging gratuito addormentato). Si aspetta /readyz, poi si riprova.
        setProblem("waking");
        if (await waitUntilReady()) await loadMe(true);
        else setProblem("unreachable");
      } else setProblem("unreachable");
    }
  }, []);

  useEffect(() => {
    const on = () => {
      setOffline(false);
      if (session) void loadMe();
    };
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, [session, loadMe]);

  useEffect(() => {
    if (session) void loadMe();
    else {
      setMe(null);
      applyTextSize(undefined);
    }
    // La famiglia dipende dall'utente, non dal token rinnovato.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.userId]);

  function go(v: View) {
    // CR-004: con una prova orale a metà prima si chiede (e il microfono si ferma).
    if (v !== view && !mayLeave(() => move(v))) return;
    move(v);
  }

  function move(v: View) {
    setView(v);
    sessionStorage.setItem(VIEW_KEY, v);
    // Il titolo della nuova schermata prende il focus solo se nel frattempo non si è spostato altrove
    // (in WebKit il frame può arrivare dopo che la schermata ha già messo a fuoco un suo elemento).
    const from = document.activeElement;
    requestAnimationFrame(() => {
      const now = document.activeElement;
      if (now === from || now === document.body || now === null) document.getElementById("page-title")?.focus();
    });
  }

  function openAdd(from?: HTMLElement | null) {
    screenCovered(); // un pannello sopra Studio: niente registrazione nascosta
    opener.current = from ?? (document.activeElement as HTMLElement | null);
    setAdding(true);
  }

  const closeAdd = useCallback(() => {
    setAdding(false);
    if (/^#(importa|import|aggiungi)$/.test(window.location.hash)) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    returnFocus.current = true;
  }, []);

  // Il fuoco torna dov'era nello stesso istante in cui il pannello sparisce: più tardi potrebbe toglierlo a un
  // pulsante che nel frattempo è già stato scelto.
  useLayoutEffect(() => {
    if (adding || !returnFocus.current) return;
    returnFocus.current = false;
    const back = opener.current;
    (back && document.contains(back) ? back : document.getElementById("page-title"))?.focus();
  }, [adding]);

  const profile = me?.profiles[0];
  let content;
  if (!session) content = <LoginScreen />;
  else if (problem === "missing") {
    content = <HouseholdSetup onCreated={(m) => {
      setProblem(null);
      setMe(m);
      sessionStorage.setItem(ME_KEY, JSON.stringify(m));
      applyTextSize(m.profiles[0]);
      go("today");
    }} />;
  } else if (problem === "forbidden") {
    content = (
      <main className="import">
        <h1 id="page-title" tabIndex={-1}>Accesso non consentito</h1>
        <p className="notice" role="alert">Questo account non appartiene a nessuna famiglia.</p>
      </main>
    );
  } else if (problem === "waking") {
    content = (
      <main className="import">
        <h1 id="page-title" tabIndex={-1}>Passo si sta svegliando</h1>
        <p className="notice" role="status">
          Se nessuno lo usa da un po&apos;, Passo si mette a riposo. Ci vuole circa un minuto: la pagina si apre da
          sola quando è pronto.
        </p>
      </main>
    );
  } else if (problem === "unreachable") {
    content = (
      <main className="import">
        <h1 id="page-title" tabIndex={-1}>Servizio non disponibile</h1>
        <p className="notice" role="alert">
          Non riesco a raggiungere Passo. Controlla la connessione e riprova tra qualche minuto. In locale
          verifica che lo stack sia avviato (make up, make migrate, make seed).
        </p>
        <button type="button" className="secondary" onClick={() => void loadMe()}>Riprova</button>
      </main>
    );
  } else if (me) {
    if (view === "agenda") content = <AgendaScreen key={changes} onAdd={openAdd} />;
    else if (view === "today" && profile) {
      content = <TodayScreen key={`${profile.id}.${changes}`} userId={session.userId} profileId={profile.id} alias={profile.alias} onAdd={openAdd}
        onAgenda={() => go("agenda")}
        onRepeat={(entry) => {
          setRepeat(entry);
          go("study");
        }}
        onStudy={(ctx) => {
        setStudyStart(ctx);
        go("study");
      }} />;
    } else if (view === "study" && profile) {
      content = <StudyScreen key={profile.id} userId={session.userId} profileId={profile.id}
        hasPin={!!profile.hasPin} start={studyStart} repeat={repeat} onRepeatUsed={() => setRepeat(null)}
        onStartUsed={() => setStudyStart(null)} onToday={() => go("today")} onSources={() => go("sources")} />;
    }
    else if (view === "sources") content = <SourcesScreen synthetic={me.synthetic} />;
    else if (view === "profile" && profile) {
      content = <ProfileScreen profile={profile} onSaved={(p) => {
        setMe({ ...me, profiles: me.profiles.map((x) => (x.id === p.id ? p : x)) });
        applyTextSize(p);
      }} />;
    } else content = <ImportScreen key={session.userId} actor={session.userId} />; // demo: «Esempi guidati da foto»
  }

  const header = (
    <Header household={me?.householdLabel} alias={profile?.alias} simulated={!!me?.synthetic}
      onSignOut={session ? () => void signOut() : undefined}
      onProfile={session && me ? () => go("profile") : undefined} profileCurrent={view === "profile"} />
  );
  const banner = offline && view !== "study" && (
    <p className="notice offline-banner" role="status">
      Sei offline. Lo studio già iniziato continua in Studio; il resto torna con la rete.
    </p>
  );

  // Senza sessione (anche nell'istante in cui si esce, prima che «me» sia azzerato) niente barra laterale:
  // la schermata di accesso deve restare la stessa istanza, o i campi appena compilati si svuotano.
  if (!session || !me) {
    return (
      <>
        <a className="skip" href="#page-title">Vai al contenuto</a>
        {header}
        {content}
      </>
    );
  }
  return (
    <div className="shell">
      <a className="skip" href="#page-title">Vai al contenuto</a>
      <Sidebar alias={profile?.alias} view={view} onView={go} onAdd={openAdd} />
      <div className="shell-main" inert={adding && session ? true : undefined}>
        {header}
        {banner}
        {content}
      </div>
      {adding && session && (
        <CapturePanel key={session.userId} userId={session.userId} synthetic={me.synthetic} onClose={closeAdd}
          onApplied={() => setChanges((n) => n + 1)}
          onDetailed={() => { setAdding(false); go("import"); }}
          onAgenda={() => { setAdding(false); go("agenda"); }}
          onToday={() => { setAdding(false); go("today"); }} />
      )}
    </div>
  );
}
