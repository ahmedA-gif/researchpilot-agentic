import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  Loader2,
  KeyRound,
  UserRound,
  Copy,
  Eye,
  EyeOff,
} from "lucide-react";
import { Welcome } from "../Welcome";
import { post } from "../api";
import { errorMessage } from "../utils";
import { Modal } from "../ui";

export function refreshIdentity() {
  localStorage.removeItem("researchpilot.project.v1");
  localStorage.setItem("rp-account-update", Date.now().toString());
  window.location.replace("/");
}
type Mode = "login" | "register" | "reset" | "password";
const headings = {
  login: "Welcome back",
  register: "Create your account",
  reset: "Recover access",
  password: "Change password",
};
const labels = {
  login: "Sign in",
  register: "Create account",
  reset: "Reset password",
  password: "Save new password",
};

function AccessForm({ username }: { username?: string }) {
  const [mode, setMode] = useState<Mode>(username ? "password" : "login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [visible, show] = useState(false);
  const [code, setCode] = useState("");
  const [copied, setCopied] = useState(false);
  function switchTo(next: Mode) {
    setMode(next);
    setError("");
    show(false);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError("");
    try {
      const result = await post<{ recovery?: string }>("/auth/" + mode, data);
      if (result.recovery) setCode(result.recovery);
      else refreshIdentity();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  if (code)
    return (
      <div className="save-code">
        <KeyRound size={26} />
        <h2>Save your recovery code</h2>
        <p>
          Keep this code in a password manager. You’ll need it with your
          username if you forget your password. It appears only once.
        </p>
        <code>{code}</code>
        <button
          className="button"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(code);
              setCopied(true);
            } catch {
              setError("Select the code above and copy it manually.");
            }
          }}
        >
          <Copy size={15} />
          {copied ? "Copied" : "Copy code"}
        </button>
        {error && <p role="alert">{error}</p>}
        <button className="button primary" onClick={refreshIdentity}>
          I saved it. Open workspace <ArrowRight size={16} />
        </button>
      </div>
    );
  return (
    <form key={mode} onSubmit={submit} className="access-form">
      {!username && <h2>{headings[mode]}</h2>}
      <p>
        {mode === "login"
          ? "Sign in to your personal research workspace."
          : mode === "register"
            ? "Choose a username and a passphrase. We’ll give you a private recovery code."
            : mode === "reset"
              ? "Enter your username, saved code and a new passphrase."
              : "Changing your password replaces your recovery code and signs out other sessions."}
      </p>
      {username ? (
        <label>
          Current password
          <input
            type="password"
            name="current"
            autoComplete="current-password"
            required
          />
        </label>
      ) : (
        <label>
          Username
          <input
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            minLength={3}
            maxLength={48}
            pattern="[A-Za-z0-9][A-Za-z0-9_.\-]{2,47}"
            title="3–48 letters, digits, dots, underscores or hyphens. Start with a letter or digit."
            placeholder="e.g. sam.rivera"
          />
        </label>
      )}
      {mode === "reset" && (
        <label>
          Recovery code
          <input name="recovery" type="password" autoComplete="off" required />
        </label>
      )}
      <label htmlFor="passphrase">
        {mode === "login"
          ? "Password"
          : mode === "register"
            ? "Password"
            : "New password"}
      </label>
      <div className="pass-field">
        <input
          id="passphrase"
          name="password"
          type={visible ? "text" : "password"}
          minLength={mode === "login" ? 1 : 15}
          maxLength={256}
          required
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          placeholder={
            mode === "login" ? "Enter your password" : "At least 15 characters"
          }
        />
        <button
          type="button"
          aria-label={visible ? "Hide password" : "Show password"}
          onClick={() => show(!visible)}
        >
          {visible ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>
      </div>
      {mode === "login" && (
        <button
          type="button"
          className="forgot"
          disabled={busy}
          onClick={() => switchTo("reset")}
        >
          Forgot password?
        </button>
      )}
      {error && (
        <div role="alert" className="error-box">
          {error}
        </div>
      )}
      <button type="submit" className="button primary" disabled={busy}>
        {labels[mode]}
        {busy ? (
          <Loader2 size={17} className="spin" />
        ) : (
          <ArrowRight size={17} />
        )}
      </button>
      {!username && (
        <div className="access-swap">
          {mode === "login"
            ? "New to ResearchPilot? "
            : "Already have access? "}
          <button
            type="button"
            disabled={busy}
            onClick={() => switchTo(mode === "login" ? "register" : "login")}
          >
            {mode === "login" ? "Create account" : "Sign in"}
          </button>
        </div>
      )}
    </form>
  );
}

export function Login() {
  return (
    <div className="login-shell">
      <Welcome />
      <div className="login-card">
        <AccessForm />
      </div>
    </div>
  );
}

export function AccountMenu({ username }: { username: string }) {
  const [open, setOpen] = useState(false);
  const [changing, change] = useState(false);
  const [error, fail] = useState("");
  async function logout(all: boolean) {
    try {
      await post("/auth/logout?everywhere=" + all, {});
      refreshIdentity();
    } catch (e) {
      fail(errorMessage(e));
    }
  }
  return (
    <>
      <button
        className="account-button"
        aria-label="Manage account"
        onClick={() => {
          change(false);
          setOpen(true);
        }}
      >
        {username.slice(0, 2).toUpperCase()}
      </button>
      {open && (
        <Modal
          title={changing ? "Change password" : "Your account"}
          onClose={() => setOpen(false)}
        >
          <div className="account-panel">
            <strong>
              <UserRound size={17} /> {username}
            </strong>
            {changing ? (
              <AccessForm username={username} />
            ) : (
              <>
                <button className="button" onClick={() => change(true)}>
                  Change password
                </button>
                <button
                  className="button primary"
                  onClick={() => void logout(false)}
                >
                  Sign out
                </button>
                <button className="text-link" onClick={() => void logout(true)}>
                  Sign out on all devices
                </button>
                {error && <p role="alert">{error}</p>}
              </>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
