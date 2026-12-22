import { useEffect } from "react";
import { ApiError, errorMessage } from "./api";
import { Logo } from "./Logo";
import { ErrorText } from "./ui";

export function SensitiveActionError({ cause }: { cause: unknown }) {
  if (!cause) return null;
  const verificationRequired = cause instanceof ApiError && cause.status === 403 &&
    (cause.detail as { code?: string } | undefined)?.code === "fresh_authentication_required";
  return <>
    <ErrorText message={errorMessage(cause)} />
    {verificationRequired && <a className="button secondary" href="/api/auth/login?step_up=true"
      target="_blank" rel="noopener noreferrer" onClick={event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        window.open(event.currentTarget.href + "&close_after=true", "_blank", "noopener");
      }}>Verify identity to continue</a>}
  </>;
}

export function FreshAuthenticationResult() {
  const query = new URLSearchParams(location.search);
  const failed = query.get("authentication") === "failed";
  const closeAfter = query.get("close") === "1";
  const resumed = query.get("resume") === "1";
  useEffect(() => {
    if (failed) return;
    if (typeof BroadcastChannel === "function") {
      const channel = new BroadcastChannel("pathodesk-session");
      channel.postMessage("verified");
      channel.close();
    }
    if (closeAfter) window.close();
  }, [failed, closeAfter]);
  return <main className="auth-page"><div className="auth-column">
    <header className="auth-brand"><Logo surface="light" /></header>
    <section className="auth-card">
      <h1>{failed ? "Identity verification incomplete" : "Identity verified"}</h1>
      <p>{failed ? "Return to the original tab and verify with the same account, or sign in again if that session ended."
        : resumed ? "Return to the original PathoDesk tab to continue editing. Your working copy and selected specimen are still there."
        : "Return to the original tab to finish the action. Your entries are still there."}</p>
      <button className="button secondary" onClick={() => window.close()}>Close this tab</button>
    </section>
  </div></main>;
}
