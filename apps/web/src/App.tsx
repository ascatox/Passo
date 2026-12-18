import { useCallback, useEffect, useState } from "react";
import { type AuthSession, currentSession, onSessionChange, signOut } from "./api/auth";
import { api, ApiError } from "./api/client";
import type { Me, StudentProfile } from "./api/types";
import { AgendaScreen } from "./components/AgendaScreen";
import { Header, type View } from "./components/Header";
import { ImportScreen } from "./components/ImportScreen";
import { LoginScreen } from "./components/LoginScreen";
import { ProfileScreen } from "./components/ProfileScreen";
import { TodayScreen } from "./components/TodayScreen";

const VIEW_KEY = "passo.view";

function applyTextSize(p: StudentProfile | undefined) {
  // RF01: dimensione del testo dal profilo, per tutta l'interfaccia.
  document.documentElement.dataset.textSize = p?.textSize ?? "NORMAL";
}

export function App() {
  const [session, setSession] = useState<AuthSession | null>(() => currentSession());
  const [me, setMe] = useState<Me | null>(null);
  const [problem, setProblem] = useState<"forbidden" | "unreachable" | null>(null);
  const [view, setView] = useState<View>(() => (sessionStorage.getItem(VIEW_KEY) as View | null) ?? "import");

  useEffect(() => onSessionChange(setSession), []);

  const loadMe = useCallback(async () => {
    setProblem(null);
    try {
      const m = await api<Me>("/v1/me");
      setMe(m);
      applyTextSize(m.profiles[0]);
    } catch (err) {
      setMe(null);
      if (err instanceof ApiError && err.status === 403) setProblem("forbidden");
      else if (!(err instanceof ApiError && err.status === 401)) setProblem("unreachable");
    }
  }, []);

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
    setView(v);
    sessionStorage.setItem(VIEW_KEY, v);
    requestAnimationFrame(() => document.getElementById("page-title")?.focus());
  }

  const profile = me?.profiles[0];
  let content;
  if (!session) content = <LoginScreen />;
  else if (problem === "forbidden") {
    content = (
      <main className="import">
        <h1 id="page-title" tabIndex={-1}>Accesso non consentito</h1>
        <p className="notice" role="alert">Questo account non appartiene più a nessuna famiglia di prova.</p>
      </main>
    );
  } else if (problem === "unreachable") {
    content = (
      <main className="import">
        <h1 id="page-title" tabIndex={-1}>Servizio non disponibile</h1>
        <p className="notice" role="alert">
          Non riesco a raggiungere Passo. Controlla che lo stack sia avviato (make up, make migrate, make seed).
        </p>
        <button type="button" className="secondary" onClick={() => void loadMe()}>Riprova</button>
      </main>
    );
  } else if (me) {
    if (view === "agenda") content = <AgendaScreen />;
    else if (view === "today" && profile) content = <TodayScreen key={profile.id} profileId={profile.id} />;
    else if (view === "profile" && profile) {
      content = <ProfileScreen profile={profile} onSaved={(p) => {
        setMe({ ...me, profiles: me.profiles.map((x) => (x.id === p.id ? p : x)) });
        applyTextSize(p);
      }} />;
    } else content = <ImportScreen key={session.userId} actor={session.userId} />;
  }

  return (
    <>
      <a className="skip" href="#page-title">Vai al contenuto</a>
      <Header household={me?.householdLabel} alias={profile?.alias} view={me ? view : undefined}
        onView={me ? go : undefined} onSignOut={session ? () => void signOut() : undefined} />
      {content}
    </>
  );
}
