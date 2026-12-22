import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { api, errorMessage, setBrowserIdentity } from "./api";
import { AccessContext, type SignOutGuard } from "./access";
import { Administration, DevelopmentOverview } from "./Administration";
import { ActivateAccount } from "./AccountAdministration";
import { RestrictedWorkspace } from "./ClinicalAccess";
import { Logo } from "./Logo";
import { DecisionDialog, ErrorText } from "./ui";
import { PersonalSettings, WorkspaceAppearance } from "./WorkspaceAppearance";

type Account = { id: string; name: string; roles: string[]; csrf: string; permissions?: string[]; security_url?: string;
  workspace_preferences?: boolean; idle_expires_at?: number; expires_at?: number; server_time?: number; idle_timeout?: number };
const activityInterval = 30_000;
const warningInterval = 120_000;

export function AuthenticationGate({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<Account>();
  const [locked, setLocked] = useState(true);
  const [checked, setChecked] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [personalSettings, setPersonalSettings] = useState<string>();
  const signOutGuard = useRef<SignOutGuard | undefined>(undefined);
  const registerSignOut = useCallback((guard: SignOutGuard) => {
    signOutGuard.current = guard;
    return () => { if (signOutGuard.current === guard) signOutGuard.current = undefined; };
  }, []);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const retrySession = useRef<() => void>(() => {});
  const recordActivity = useRef<() => void>(() => {});
  const [warning, setWarning] = useState<"idle" | "absolute">();

  useEffect(() => {
    let active = true;
    let identity: Account | undefined;
    let lastActivity = -Infinity;
    let pendingActivity = false;
    async function check(engaged = false) {
      if (request.current) {
        pendingActivity ||= engaged;
        return;
      }
      const current = new AbortController();
      request.current = current;
      try {
        const activity = engaged && identity?.idle_expires_at !== undefined;
        const response = await fetch(activity ? "/api/auth/activity" : "/api/auth/session", {
          signal: current.signal, cache: "no-store",
          ...(activity && identity ? {
            method: "POST",
            headers: { "X-PathoDesk-User": identity.id, "X-PathoDesk-CSRF": identity.csrf },
          } : {}),
        });
        if (!response.ok) {
          if (activity && [401, 403].includes(response.status)) {
            // Another tab may have replaced the cookie or CSRF value.
            request.current = null;
            await check();
            return;
          }
          if (response.status !== 401) throw new Error("Identity verification is unavailable.");
          if (active && !current.signal.aborted) {
            identity = undefined;
            pendingActivity = false;
            setBrowserIdentity();
            setLocked(true);
            setUnavailable(false);
            setError("");
          }
          return;
        }
        const next: Account = await response.json();
        if (!next.id || !next.csrf) throw new Error("Identity verification is unavailable.");
        if (active && !current.signal.aborted) {
          if (next.id !== identity?.id) {
            lastActivity = -Infinity;
            pendingActivity = false;
          }
          identity = next;
          setBrowserIdentity(next);
          setAccount(next);
          setLocked(false);
          setUnavailable(false);
          setError("");
          const now = next.server_time ?? Date.now();
          const idleWarning = Math.min(warningInterval, (next.idle_timeout ?? 900) * 200);
          setWarning(next.expires_at !== undefined && next.expires_at - now <= warningInterval ? "absolute" :
            next.idle_expires_at !== undefined && next.idle_expires_at - now <= idleWarning ? "idle" : undefined);
        }
      } catch {
        if (active && !current.signal.aborted) {
          setBrowserIdentity();
          identity = undefined;
          pendingActivity = false;
          setLocked(true);
          setUnavailable(true);
        }
      } finally {
        if (request.current === current) {
          request.current = null;
          if (active && pendingActivity && identity) {
            pendingActivity = false;
            void check(true);
          }
        }
        if (active && !current.signal.aborted) setChecked(true);
      }
    }
    function poll() { void check(); }
    function signalActivity(force = false) {
      if (!identity?.idle_expires_at || document.visibilityState !== "visible") return;
      const interval = Math.min(activityInterval, Math.max(1000,
        (identity.idle_expires_at - (identity.server_time ?? Date.now())) / 4));
      if (!force && performance.now() - lastActivity < interval) return;
      lastActivity = performance.now();
      void check(true);
    }
    function userActivity(event: Event) { if (event.isTrusted) signalActivity(); }
    function lock() {
      request.current?.abort();
      request.current = null;
      identity = undefined;
      pendingActivity = false;
      setBrowserIdentity();
      setLocked(true);
      void check();
    }
    retrySession.current = () => {
      setChecked(false);
      setUnavailable(false);
      void check();
    };
    recordActivity.current = () => signalActivity(true);
    void check();
    const timer = window.setInterval(poll, 5000);
    const signals = ["pointerdown", "keydown", "input", "wheel", "touchmove"];
    for (const signal of signals) window.addEventListener(signal, userActivity, { passive: true, capture: true });
    window.addEventListener("focus", poll);
    window.addEventListener("online", poll);
    window.addEventListener("pathodesk:session-required", lock);
    const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("pathodesk-session") : undefined;
    if (channel) channel.onmessage = event => { if (event.data === "signed-out") lock(); else poll(); };
    return () => {
      active = false;
      request.current?.abort();
      window.clearInterval(timer);
      for (const signal of signals) window.removeEventListener(signal, userActivity, true);
      window.removeEventListener("focus", poll);
      window.removeEventListener("online", poll);
      window.removeEventListener("pathodesk:session-required", lock);
      channel?.close();
      setBrowserIdentity();
    };
  }, []);

  async function logout(save: boolean) {
    if (leaving) return;
    setSigningOut(false);
    setLeaving(true);
    try {
      if (save && (!signOutGuard.current || !await signOutGuard.current.save())) return;
      const result = await api<{ redirect: string }>("/auth/logout", { method: "POST" });
      if (typeof BroadcastChannel === "function") {
        const channel = new BroadcastChannel("pathodesk-session");
        channel.postMessage("signed-out");
        channel.close();
      }
      setBrowserIdentity();
      flushSync(() => {
        setAccount(undefined);
        setLocked(true);
      });
      window.location.replace(result.redirect);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLeaving(false);
    }
  }

  const login = "/api/auth/login?" + new URLSearchParams({ return_to: location.pathname + location.search });
  const resume = account ? "/api/auth/login?" + new URLSearchParams({ resume_user: account.id }) : login;
  const separateWorkspace = location.pathname.startsWith("/administration") ||
    (account?.permissions !== undefined && !account.permissions.includes("patient.read"));
  return <>
    {account && <div key={account.id} hidden={locked} inert={locked}>
      <WorkspaceAppearance userId={account.id} locked={locked} persistent={account.workspace_preferences === true}
        local={account.permissions === undefined || new URLSearchParams(location.search).get("storage") === "temporary"}>
      {!locked && <div className="account-bar"><details>
        <summary>{account.name}</summary>
        <div className="account-menu form-stack">
          <p>{account.roles.join(", ")}</p>
          {account.workspace_preferences &&
            <button type="button" className="button secondary compact"
              onClick={event => {
                event.currentTarget.closest("details")?.removeAttribute("open");
                if (separateWorkspace) setPersonalSettings(account.id);
                else window.dispatchEvent(new Event("pathodesk:personal-settings"));
              }}>Personal settings</button>}
          {account.security_url && <a href={account.security_url} target="_blank" rel="noopener noreferrer">Account security</a>}
          {account.permissions?.some(code => ["account.directory", "laboratory.read", "referral.manage", "audit.administrative"].includes(code)) &&
            <a href="/administration" target="_blank" rel="noopener noreferrer">Administration</a>}
          <button type="button" className="button secondary compact" disabled={leaving} onClick={() => setSigningOut(true)}>Sign out</button>
        </div>
      </details>
        <ErrorText message={error} />
        {warning && <div className="account-session-warning">
          <span role="status">{warning === "absolute" ? "Your session is ending soon. Save your work." :
            "The workspace will lock soon due to inactivity."}</span>
          {warning === "idle" && <button className="button secondary compact" onClick={recordActivity.current}>Stay signed in</button>}
        </div>}
      </div>}
      <AccessContext.Provider value={{ ...account, locked, registerSignOut }}>
        {location.pathname === "/administration/development"
          ? <DevelopmentOverview allowed={account.permissions?.includes("account.directory") === true &&
            account.roles.includes("Development Superadmin")} />
          : location.pathname === "/administration"
          ? <Administration allowed={account.permissions?.includes("account.directory") === true}
            development={account.roles.includes("Development Superadmin")}
            manage={account.permissions?.includes("account.manage") === true}
            administratorRoles={account.permissions?.includes("account.manage_administrators") === true}
            currentUser={account.id} />
          : account.permissions && !account.permissions.includes("patient.read") ? <RestrictedWorkspace /> : children}
      </AccessContext.Provider>
      {personalSettings === account.id && !locked && separateWorkspace &&
        <PersonalSettings close={() => setPersonalSettings(undefined)} />}
      </WorkspaceAppearance>
    </div>}
    {locked && <main className="auth-page">
      <div className="auth-column">
        <header className="auth-brand"><Logo surface="light" /><p>Pathology reporting workspace</p></header>
        <section className="auth-card" aria-labelledby="auth-heading">
          <h1 id="auth-heading">{account ? unavailable ? "Connection unavailable" : "Workspace locked" : unavailable
            ? "Sign-in service unavailable" : "Welcome to PathoDesk"}</h1>
          {!checked ? <p role="status">Checking your session…</p> : unavailable ? <>
            <ErrorText message="PathoDesk could not check your session and will retry automatically." />
            {account && <p>Your working copy will be available after you reconnect as the same user.</p>}
            <button type="button" className="button primary" onClick={retrySession.current}>Retry connection</button>
          </> : account ? <>
            <p>Sign in as the same user to resume your working copy.</p>
            <a className="button primary" href={resume} target="_blank" rel="noopener noreferrer">Sign in in a new tab</a>
          </> : <>
            <ErrorText message={new URLSearchParams(location.search).get("authentication") === "failed"
              ? "Sign-in could not be completed. Try again or contact your administrator." : ""} />
            <a className="button primary" href={login}>Sign in</a>
          </>}
        </section>
        <footer className="auth-footer"><p>PathoDesk · Local development environment</p><p>Synthetic data only</p></footer>
      </div>
    </main>}
    {signingOut && !locked && <DecisionDialog decision={{ title: "Sign out",
      message: signOutGuard.current ? "This workspace contains unsaved report changes." : "Signing out closes this workspace.",
      actions: signOutGuard.current ? [
        ...(signOutGuard.current.canSave ? [{ label: "Save and sign out", value: "save" }] : []),
        { label: "Discard and sign out", value: "logout", destructive: true },
      ] : [{ label: "Sign out", value: "logout" }],
    }} choose={value => { if (value) void logout(value === "save"); else setSigningOut(false); }} />}
  </>;
}
