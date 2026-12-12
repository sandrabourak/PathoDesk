import { createRoot } from "react-dom/client";
import { App } from "./App";
import { AuthenticationGate } from "./AuthenticationGate";
import { ActivateAccount } from "./AccountAdministration";
import "./styles.css";

createRoot(document.getElementById("root")!).render(location.pathname === "/activate"
  ? <ActivateAccount /> : <AuthenticationGate><App /></AuthenticationGate>);
