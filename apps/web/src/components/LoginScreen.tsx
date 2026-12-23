import { useState } from "react";
import { AuthError, signIn } from "../api/auth";

/** Accesso con Supabase Auth (B08): account della famiglia o account di prova di famiglie fittizie. */
export function LoginScreen() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password);
    } catch (err) {
      setError(err instanceof AuthError && err.kind === "credentials"
        ? "Email o password non corrette."
        : "Non riesco a raggiungere il servizio di accesso. Controlla che lo stack sia avviato (make up).");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1 id="page-title" tabIndex={-1}>Accedi a Passo</h1>
      <p className="hint">Usa l&apos;account della tua famiglia. Per provare senza dati veri ci sono gli account di
        famiglie fittizie, per esempio profilo-a@passo.test (password nel README).</p>
      <form onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="login-email">Email</label>
          <input id="login-email" type="email" autoComplete="username" value={email} required
            aria-invalid={!!error} aria-describedby="login-error" onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="login-password">Password</label>
          <input id="login-password" type="password" autoComplete="current-password" value={password} required
            aria-invalid={!!error} aria-describedby="login-error" onChange={(e) => setPassword(e.target.value)} />
        </div>
        {error && <p className="error" id="login-error" role="alert">{error}</p>}
        <button type="submit" className="primary" disabled={busy || !email || !password}>Accedi</button>
      </form>
    </main>
  );
}
