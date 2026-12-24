import { Welcome } from "../Welcome";
import { useState } from "react";
import type { FormEvent } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import { post } from "../api";
import { errorMessage } from "../utils";

export function Login({ onSuccess }: { onSuccess: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await post("/auth/login", { password });
      onSuccess();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="login-shell">
      <Welcome />
      <form className="glass login-card" onSubmit={submit}>
        <h2>Sign in</h2>
        <p>Enter your password to open your research workspace.</p>
        <label>
          Workspace password
          <input
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <div role="alert" className="error-box">
            {error}
          </div>
        )}
        <button className="button primary" disabled={busy}>
          {busy ? (
            <Loader2 size={16} className="spin" />
          ) : (
            <ArrowRight size={16} />
          )}
          Open workspace
        </button>
      </form>
    </div>
  );
}
