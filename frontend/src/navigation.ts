import { useEffect, useRef, useState } from "react";

export type Destination = { page: "home" | "reports" | "search" | "administration" | "development" | "missing" } |
  { page: "report" | "patient"; id: string };

export function destination(): Destination {
  const path = location.pathname.replace(/\/$/, "") || "/";
  if (path === "/") return { page: "home" };
  if (path === "/cases" || path === "/reports") return { page: "reports" };
  if (path === "/administration") return { page: "administration" };
  if (path === "/administration/development") return { page: "development" };
  if (path === "/patients") return { page: "search" };
  const match = /^\/(reports|patients)\/([\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})$/i.exec(path);
  return match ? { page: match[1] === "reports" ? "report" : "patient", id: match[2].toLowerCase() } : { page: "missing" };
}

export function destinationUrl(route: Destination) {
  const path = route.page === "report" ? "/reports/" + route.id : route.page === "patient" ? "/patients/" + route.id
    : route.page === "search" ? "/patients" : route.page === "home" ? "/"
    : route.page === "administration" ? "/administration"
    : route.page === "development" ? "/administration/development" : "/cases";
  return path + (new URLSearchParams(location.search).get("storage") === "temporary" ? "?storage=temporary" : "");
}

export function useNavigation(initial: Destination, onHistory: (route: Destination, delta: number) => void) {
  const [route, setRoute] = useState(initial);
  const current = useRef(initial);
  const index = useRef<number>(history.state?.pathodeskIndex ?? 0);
  const restored = useRef<(() => void) | null>(null);
  const target = useRef<{ route: Destination; index: number } | null>(null);
  const handler = useRef(onHistory);
  handler.current = onHistory;
  useEffect(() => {
    const scrollMode = history.scrollRestoration;
    history.scrollRestoration = "manual";
    history.replaceState({ pathodeskIndex: index.current }, "");
    function pop() {
      const observed = history.state?.pathodeskIndex;
      if (target.current && observed === target.current.index) {
        index.current = target.current.index;
        current.current = target.current.route;
        setRoute(current.current);
        target.current = null;
        return;
      }
      if (restored.current && observed === index.current) {
        const resume = restored.current;
        restored.current = null;
        resume();
        return;
      }
      if (typeof observed !== "number" || observed === index.current) return;
      const next = destination();
      const delta = observed - index.current;
      restored.current = () => handler.current(next, delta);
      history.go(-delta);
    }
    window.addEventListener("popstate", pop);
    return () => {
      history.scrollRestoration = scrollMode;
      window.removeEventListener("popstate", pop);
    };
  }, []);

  function commit(next: Destination, delta?: number) {
    if (delta) {
      target.current = { route: next, index: index.current + delta };
      history.go(delta);
      return;
    }
    if (destinationUrl(next) !== destinationUrl(current.current) || next.page !== current.current.page) {
      history.pushState({ pathodeskIndex: ++index.current }, "", destinationUrl(next));
    }
    current.current = next;
    setRoute(next);
  }
  return { route, commit };
}
