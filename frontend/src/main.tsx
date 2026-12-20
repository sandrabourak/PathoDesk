import { installFieldFocusTracking } from "./fieldFocus";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { AuthenticationGate } from "./AuthenticationGate";
import { ActivateAccount } from "./AccountAdministration";
import { FreshAuthenticationResult } from "./FreshAuthentication";
import "./appearance.css";
import "./styles.css";
import "./actions.css";

const stopFieldFocusTracking = installFieldFocusTracking();
if (import.meta.hot) import.meta.hot.dispose(stopFieldFocusTracking);
createRoot(document.getElementById("root")!).render(location.pathname === "/activate" ? <ActivateAccount />
  : location.pathname === "/authentication-verified" ? <FreshAuthenticationResult />
  : <AuthenticationGate><App /></AuthenticationGate>);
