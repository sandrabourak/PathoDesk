import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { SelectOption } from "./FormSelections";

export type CaseRow = {
  id: string; patient_id: string; report_id: string | null; accession: string;
  first_name: string | null; middle_names: string | null; last_name: string | null;
  received: string | null; materials: string[]; specimen_count: number;
  assigned_pathologist_id: string | null; pathologist: string | null; status: string | null;
};
export type Sort = "received" | "accession" | "patient" | "material" | "pathologist" | "status";
export type Criteria = {
  view: "mine" | "all" | "unassigned"; search: string; sort: Sort; descending: boolean;
  materials: string[]; statuses: string[]; start: string | null; end: string | null; assignee: string | null;
};
type Batch = { rows: CaseRow[]; cursor: string | null; laboratory_timezone?: string };

function request<T>(operation: string, data: unknown, signal: AbortSignal) {
  return api<T>("/persistent/case-registry/" + operation, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data), signal,
  });
}

export function useChoices(category: string, search: string) {
  const term = search.trim();
  const [result, setResult] = useState<{ term: string; options: SelectOption[]; failed: boolean }>();
  useEffect(() => {
    const controller = new AbortController();
    setResult(undefined);
    const timer = setTimeout(() => {
      request<SelectOption[]>("options", { category, search: term }, controller.signal).then(
        options => { if (!controller.signal.aborted) setResult({ term, options, failed: false }); },
        () => { if (!controller.signal.aborted) setResult({ term, options: [], failed: true }); });
    }, term ? 280 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [category, term]);
  return result?.term === term ? { ...result, loading: false } : { options: [], failed: false, loading: true };
}

type MatchingCriteria = Omit<Criteria, "sort" | "descending">;
const countUnavailable = "Case count unavailable.";

export function useRegistryCount(criteria: MatchingCriteria, enabled: boolean, delay: boolean, refresh: number) {
  const { view, search, materials, statuses, start, end, assignee } = criteria;
  const key = JSON.stringify({ view, search,
    materials: [...materials].sort(), statuses: [...statuses].sort(), start, end, assignee });
  const debounce = useRef(delay);
  useLayoutEffect(() => { debounce.current = delay; }, [delay]);
  const [result, setResult] = useState<{ key: string; refresh: number; value: number | string }>();
  useEffect(() => {
    setResult(undefined);
    if (!enabled) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = setTimeout(async () => {
      try {
        const { count } = await request<{ count: number }>("count", JSON.parse(key), signal);
        const value = Number.isSafeInteger(count) && count >= 0 ? count : countUnavailable;
        if (!signal.aborted) setResult({ key, refresh, value });
      } catch (cause) {
        const value = cause instanceof ApiError && cause.status === 404
          ? "Case count unavailable. Save your work and restart the PathoDesk launcher."
          : countUnavailable;
        if (!signal.aborted) setResult({ key, refresh, value });
      }
    }, debounce.current ? 300 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [key, enabled, refresh]);
  if (!enabled) return "";
  return result?.key === key && result.refresh === refresh ? result.value : "Counting cases…";
}

export function useRegistry(criteria: Criteria, enabled: boolean, delay: boolean, refresh: number,
  setTimezone: (timezone: string) => void) {
  const key = JSON.stringify(criteria);
  const [batch, setBatch] = useState<(Batch & { earlier: boolean })>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [accessDenied, setAccessDenied] = useState(false);
  const more = useRef<() => void>(() => {});
  const earlier = useRef<HTMLDivElement>(null);
  const previous = useRef<() => void>(() => {});
  const retry = useRef<() => void>(() => {});
  const anchor = useRef<{ element: Element; top: number } | null>(null);
  // Only encrypted boundaries survive a detail visit. Always reauthorize and refetch rows.
  const resume = useRef({ key: "", start: null as string | null, cursors: [] as (string | null)[] });
  const lastRefresh = useRef(refresh);
  const sentinel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setBatch(undefined);
    setError("");
    setLoading(enabled);
    if (!enabled) return;
    const controller = new AbortController();
    const { signal } = controller;
    let pending = false;
    if (resume.current.key !== key || refresh !== lastRefresh.current) {
      resume.current = { key, start: null, cursors: [] };
    }
    lastRefresh.current = refresh;
    const history = resume.current.cursors;
    const pages: { start: string | null; batch: Batch }[] = [];
    async function load(back = false) {
      if (pending || signal.aborted) return;
      const cursor = back ? history.at(-1) : pages.length ? pages.at(-1)!.batch.cursor : resume.current.start;
      if (back ? !history.length : pages.length && !cursor) return;
      pending = true;
      retry.current = () => load(back);
      setLoading(true);
      setError("");
      try {
        const page = await request<Batch>("search", { ...JSON.parse(key), cursor }, signal);
        if (signal.aborted) return;
        setAccessDenied(false);
        if (page.laboratory_timezone) setTimezone(page.laboratory_timezone);
        // Preserve the visible row when evicting the distant end of the window.
        if (back || pages.length === 10) {
          const table = sentinel.current?.previousElementSibling;
          const element = table?.querySelector(back ? "tbody tr:first-child" : "tbody tr:last-child");
          if (element) anchor.current = { element, top: element.getBoundingClientRect().top };
        }
        const item = { start: cursor ?? null, batch: page };
        if (back) {
          history.pop();
          pages.unshift(item);
          if (pages.length > 10) pages.pop();
        } else {
          pages.push(item);
          if (pages.length > 10) history.push(pages.shift()!.start);
        }
        resume.current.start = pages[0].start;
        const rows = new Map<string, CaseRow>();
        for (const item of pages) for (const row of item.batch.rows) rows.set(row.id, row);
        setBatch({ rows: Array.from(rows.values()), cursor: pages.at(-1)!.batch.cursor, earlier: !!history.length });
      } catch (cause) {
        if (signal.aborted) return;
        if (cause instanceof ApiError && [401, 403].includes(cause.status)) {
          setAccessDenied(true);
          pages.length = history.length = 0;
          resume.current.start = null;
          setBatch(undefined);
          retry.current = () => load();
          setError(cause.status === 403 ? "Case access denied." : "Sign in again to view cases.");
        } else if (cause instanceof ApiError && cause.status === 422) {
          pages.length = history.length = 0;
          resume.current.start = null;
          retry.current = () => load();
          setError("Check your criteria or retry to refresh expired results.");
        } else setError("Cases could not be retrieved. Check your connection and retry.");
      } finally {
        pending = false;
        if (!signal.aborted) setLoading(false);
      }
    }
    const timer = setTimeout(() => {
      more.current = load;
      previous.current = () => load(true);
      void load();
    }, delay ? 300 : 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
      more.current = previous.current = retry.current = () => {};
    };
  }, [key, enabled, delay, refresh, setTimezone]);

  useLayoutEffect(() => {
    const saved = anchor.current;
    anchor.current = null;
    const workspace = sentinel.current?.closest(".shell-workspace");
    if (saved?.element.isConnected && workspace) {
      workspace.scrollTop += saved.element.getBoundingClientRect().top - saved.top;
    }
  }, [batch]);

  useEffect(() => {
    if (!batch?.earlier || loading || error || !earlier.current || !window.IntersectionObserver) return;
    let active = true;
    const observer = new IntersectionObserver(entries => {
      if (active && entries.some(item => item.isIntersecting)) previous.current();
    }, { rootMargin: "200px" });
    observer.observe(earlier.current);
    return () => { active = false; observer.disconnect(); };
  }, [batch, loading, error]);

  useEffect(() => {
    if (!batch?.cursor || loading || error || !sentinel.current || !window.IntersectionObserver) return;
    let active = true;
    const observer = new IntersectionObserver(entries => {
      if (active && entries.some(item => item.isIntersecting)) more.current();
    }, { rootMargin: "400px" });
    observer.observe(sentinel.current);
    return () => { active = false; observer.disconnect(); };
  }, [batch, loading, error]);

  return { batch, loading, error, accessDenied, sentinel, earlier, back: () => previous.current(),
    load: () => error ? retry.current() : more.current() };
}
