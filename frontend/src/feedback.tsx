import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { IconButton } from "./actions";
import { Icon, type IconName } from "./icons";

type Meaning = "success" | "error" | "warning" | "info" | "pending" | "neutral";
const glyphs = {
  success: "success", error: "error", warning: "warning", info: "info", pending: "loading", neutral: "edit",
} satisfies Record<Meaning, IconName>;

export function OperationStatus({ meaning, children, announce = true }: {
  meaning: Meaning; children: ReactNode; announce?: boolean;
}) {
  return <p className="operation-status feedback-meaning" data-meaning={meaning} role={announce ? "status" : undefined}>
    <Icon name={glyphs[meaning]} size="small" />{children}
  </p>;
}

export function InlineFeedback({ meaning, title, children }: {
  meaning: "error" | "warning" | "info"; title: string; children?: ReactNode;
}) {
  return <div className="inline-feedback feedback-meaning" data-meaning={meaning}
    role={meaning === "error" ? "alert" : "status"}>
    <Icon name={glyphs[meaning]} size="inline" />
    <div><p>{title}</p>{children && <div className="feedback-detail">{children}</div>}</div>
  </div>;
}

type Acknowledgment = { id: string; title: string; detail?: string };
const Notify = createContext<(item: Acknowledgment) => void>(() => {});
export const useSuccessNotification = () => useContext(Notify);

function Notification({ item, dismiss }: { item: Acknowledgment; dismiss: (id: string) => void }) {
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const remaining = useRef(5000);
  useEffect(() => {
    if (leaving || hovered || focused) return;
    const start = performance.now();
    const timer = window.setTimeout(() => setLeaving(true), remaining.current);
    return () => {
      window.clearTimeout(timer);
      remaining.current = Math.max(0, remaining.current - (performance.now() - start));
    };
  }, [hovered, focused, leaving]);
  useEffect(() => {
    if (!leaving) return;
    const timer = window.setTimeout(() => dismiss(item.id),
      matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 140);
    return () => window.clearTimeout(timer);
  }, [leaving, dismiss, item.id]);
  return <li className="feedback-notification feedback-meaning" data-meaning="success" data-leaving={leaving || undefined}
    onPointerEnter={() => setHovered(true)} onPointerLeave={() => setHovered(false)}
    onFocus={() => setFocused(true)} onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
    }}>
    <Icon name="success" size="inline" />
    <div><p>{item.title}</p>{item.detail && <p className="feedback-detail">{item.detail}</p>}</div>
    <IconButton icon="close" size="compact" label="Dismiss notification" onClick={() => setLeaving(true)} />
  </li>;
}

export function NotificationProvider({ children, scope }: { children: ReactNode; scope: string | null }) {
  const [items, setItems] = useState<Acknowledgment[]>([]);
  const [latest, setLatest] = useState<Acknowledgment>();
  const seen = useRef<string[]>([]);
  const stack = useRef<HTMLUListElement>(null);
  useLayoutEffect(() => {
    const host = stack.current;
    if (!host) return;
    function protectFocus() {
      if (!host) return;
      host.style.removeProperty("--notification-focus-clearance");
      const focused = document.activeElement;
      if (!(focused instanceof HTMLElement) || host.contains(focused)) return;
      const area = focused.getBoundingClientRect();
      const bounds = host.getBoundingClientRect();
      if (area.top > bounds.bottom || area.bottom < bounds.top || area.right < bounds.left || area.left > bounds.right) return;
      const shift = Math.min(bounds.top - 12, bounds.bottom - area.top + 8);
      if (shift > 0) host.style.setProperty("--notification-focus-clearance", `${shift}px`);
    }
    const observer = new ResizeObserver(protectFocus);
    observer.observe(host);
    document.addEventListener("focusin", protectFocus);
    window.addEventListener("resize", protectFocus);
    window.addEventListener("scroll", protectFocus, true);
    protectFocus();
    return () => {
      observer.disconnect();
      document.removeEventListener("focusin", protectFocus);
      window.removeEventListener("resize", protectFocus);
      window.removeEventListener("scroll", protectFocus, true);
    };
  }, [items.length]);
  const session = useRef({ scope });
  useLayoutEffect(() => {
    session.current = { scope };
    seen.current = [];
    setItems([]);
    setLatest(undefined);
    return () => { session.current = { scope: null }; };
  }, [scope]);
  const active = session.current;
  const notify = useCallback((item: Acknowledgment) => {
    if (!active.scope || session.current !== active || seen.current.includes(item.id)) return;
    seen.current = [...seen.current.slice(-63), item.id];
    setItems(current => [...current.slice(-2), item]);
    setLatest(item);
  }, [active]);
  const dismiss = useCallback((id: string) => setItems(current => current.filter(item => item.id !== id)), []);
  return <Notify.Provider value={notify}>{children}
    <div aria-live="polite" className="visually-hidden feedback-announcement" aria-atomic="true">
      {scope && active.scope === scope && latest && <span key={latest.id}>{latest.title} {latest.detail}</span>}
    </div>
    {scope && active.scope === scope && items.length > 0 && <ul ref={stack} className="feedback-notifications" aria-label="Notifications">
      {items.map(item => <Notification key={item.id} item={item} dismiss={dismiss} />)}
    </ul>}
  </Notify.Provider>;
}
