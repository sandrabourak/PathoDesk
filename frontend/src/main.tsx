import { createRoot } from "react-dom/client";
import { App } from "./App";
import { AuthenticationGate } from "./AuthenticationGate";
import "./styles.css";

createRoot(document.getElementById("root")!).render(<AuthenticationGate><App /></AuthenticationGate>);
