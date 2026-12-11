import { useEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { api, errorMessage, setBrowserIdentity } from "./api";
import { AccessContext } from "./access";
import { RestrictedWorkspace } from "./ClinicalAccess";
import { Logo } from "./Logo";
import { DecisionDialog, ErrorText } from "./ui";

type Account = { id: string; name: string; roles: string[]; csrf: string; permissions?: string[] };

export function AuthenticationGate({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<Account>();
  const [locked, setLocked] = useState(true);
  const [checked, setChecked] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);

  useEffect(() => {
    let active = true;
    async function check() {
      request.current?.abort();
      const current = new AbortController();
      request.current = current;
      try {
        const response = await fetch("/api/auth/session", { signal: current.signal, cache: "no-store" });
        if (!response.ok) {
          if (response.status !== 401) throw new Error("Identity verification is unavailable.");
          if (active && !current.signal.aborted) {
            setBrowserIdentity();
            setLocked(true);
            setError("");
          }
          return;
        }
        const next: Account = await response.json();
        if (!next.id || !next.csrf) throw new Error("Identity verification is unavailable.");
        if (active && !current.signal.aborted) {
          setBrowserIdentity(next);
          setAccount(next);
          setLocked(false);
          setError("");
        }
      } catch {
        if (active && !current.signal.aborted) {
          setBrowserIdentity();
          setLocked(true);
          setError("Identity verification is unavailable. Try again when the service is ready.");
        }
      } finally {
        if (active && !current.signal.aborted) setChecked(true);
      }
    }
    function lock() {
      setBrowserIdentity();
      setLocked(true);
      void check();
    }
    void check();
    const timer = window.setInterval(check, 5000);
    window.addEventListener("focus", check);
    window.addEventListener("pathodesk:session-required", lock);
    return () => {
      active = false;
      request.current?.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
      window.removeEventListener("pathodesk:session-required", lock);
      setBrowserIdentity();
    };
  }, []);

  async function logout() {
    setSigningOut(false);
    try {
      const result = await api<{ redirect: string }>("/auth/logout", { method: "POST" });
      setBrowserIdentity();
      flushSync(() => {
        setAccount(undefined);
        setLocked(true);
      });
      window.location.replace(result.redirect);
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  const login = "/api/auth/login?" + new URLSearchParams({ return_to: location.pathname + location.search });
  return <>
    {account && <div key={account.id + ":" + (account.permissions?.join(",") ?? "")} hidden={locked} inert={locked}>
      {!locked && <div className="account-bar"><span>{account.name}</span>
        <button type="button" className="button secondary compact" onClick={() => setSigningOut(true)}>Sign out</button>
        <ErrorText message={error} />
      </div>}
      <AccessContext.Provider value={{ ...account, locked }}>
        {account.permissions && !account.permissions.includes("patient.read") ? <RestrictedWorkspace /> : children}
      </AccessContext.Provider>
    </div>}
    {locked && <main className="workspace"><section className="panel welcome">
      <Logo decorative />
      <h1>{account ? "Workspace locked" : "Sign in to PathoDesk"}</h1>
      <ErrorText message={error || (new URLSearchParams(location.search).has("authentication")
        ? "Sign-in failed. Check your credentials, MFA, and account provisioning." : "")} />
      {!checked ? <p role="status">Checking your session…</p> : account ? <>
        <p>Sign in as the same user to resume your working copy.</p>
        <a className="button primary" href={login} target="_blank" rel="noopener noreferrer">Sign in in a new tab</a>
      </> : <a className="button primary" href={login}>Sign in</a>}
    </section></main>}
    {signingOut && !locked && <DecisionDialog decision={{ title: "Sign out",
      message: "Signing out closes this workspace. Save any draft changes you want to keep before continuing.",
      actions: [{ label: "Sign out", value: "logout" }],
    }} choose={value => { if (value) void logout(); else setSigningOut(false); }} />}
  </>;
}
