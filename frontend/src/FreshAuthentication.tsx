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
      target="_blank" rel="noopener noreferrer">Verify identity to continue</a>}
  </>;
}

export function FreshAuthenticationResult() {
  const failed = new URLSearchParams(location.search).get("authentication") === "failed";
  return <main className="auth-page"><div className="auth-column">
    <header className="auth-brand"><Logo /></header>
    <section className="auth-card">
      <h1>{failed ? "Identity verification incomplete" : "Identity verified"}</h1>
      <p>{failed ? "Return to the original tab and verify with the same account, or sign in again if that session ended."
        : "Return to the original tab to finish the action. Your entries are still there."}</p>
      <button className="button secondary" onClick={() => window.close()}>Close this tab</button>
    </section>
  </div></main>;
}
