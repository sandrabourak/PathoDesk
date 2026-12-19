import { createRoot } from "react-dom/client";
import { App } from "./App";
import { AuthenticationGate } from "./AuthenticationGate";
import { ActivateAccount } from "./AccountAdministration";
import { FreshAuthenticationResult } from "./FreshAuthentication";
import "./appearance.css";
import "./styles.css";
import "./actions.css";

createRoot(document.getElementById("root")!).render(location.pathname === "/activate" ? <ActivateAccount />
  : location.pathname === "/authentication-verified" ? <FreshAuthenticationResult />
  : <AuthenticationGate><App /></AuthenticationGate>);
