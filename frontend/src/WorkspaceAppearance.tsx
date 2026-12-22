import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { api, isBrowserUser } from "./api";
import { ErrorText, Field, Modal } from "./ui";

const sizes = ["compact", "comfortable", "large", "extra-large"] as const;
const appearances = ["hematoxylin-light", "hematoxylin-dark", "eosin-light", "eosin-dark"] as const;
type ReadingSize = typeof sizes[number];
export type Theme = typeof appearances[number];
export function appearanceSurface(theme: Theme): "light" | "dark" {
  return theme.endsWith("-dark") ? "dark" : "light";
}
type Appearance = Theme | "hematoxylin-system" | "eosin-system";
type Preference = { reading_size: ReadingSize; appearance: Appearance; sidebar_expanded: boolean };
const defaults = { reading_size: "comfortable", appearance: "hematoxylin-light", sidebar_expanded: true } satisfies Preference;
const localKey = "pathodesk.report-reading-size";
const endpoint = "/workspace/preferences";
const systemScheme = "(prefers-color-scheme: dark)";

function isReadingSize(value: unknown): value is ReadingSize {
  return sizes.some(size => size === value);
}

function isAppearance(value: unknown): value is Appearance {
  return appearances.some(theme => theme === value) || value === "hematoxylin-system" || value === "eosin-system";
}

function initialPreference(persistent: boolean, local: boolean): Preference {
  if (!persistent && local) {
    try {
      const size = localStorage.getItem(localKey);
      if (isReadingSize(size)) return { ...defaults, reading_size: size };
    } catch { /* The synthetic workspace can still use an in-memory preference. */ }
  }
  return defaults;
}

type Settings = {
  securityUrl?: string;
  surface: ReturnType<typeof appearanceSurface>;
  preference: Preference;
  change: (patch: Partial<Preference>) => void;
  retry: () => void;
  saving: boolean;
  error: string;
  retryable: boolean;
};
const AppearanceContext = createContext<Settings | null>(null);

export function useWorkspaceSurface() {
  return useContext(AppearanceContext)?.surface ?? "light";
}

export function useWorkspaceSettings() {
  return useContext(AppearanceContext);
}

export function WorkspaceAppearance({ userId, locked, persistent, local, children, securityUrl }: {
  userId: string; locked: boolean; persistent: boolean; local: boolean; children: ReactNode; securityUrl?: string;
}) {
  const [preference, setPreference] = useState(() => initialPreference(persistent, local));
  const [ready, setReady] = useState(!persistent);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [retryable, setRetryable] = useState(false);
  const [dark, setDark] = useState(false);
  const active = useRef(false);
  const pending = useRef<Partial<Preference>>({});
  const inFlight = useRef(false);
  const changeSequence = useRef(0);
  const write = useRef<AbortController | null>(null);
  const automatic = preference.appearance.endsWith("-system");
  const resolvedAppearance = locked ? defaults.appearance :
    preference.appearance.replace(/-system$/, dark ? "-dark" : "-light") as Theme;

  useLayoutEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      write.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!persistent || locked || !isBrowserUser(userId)) return;
    const sequence = changeSequence.current;
    const request = new AbortController();
    const timeout = window.setTimeout(() => {
      request.abort();
      setReady(true);
      setError("Saved preferences could not be loaded. Current settings are available.");
    }, 1200);
    api<Partial<Preference>>(endpoint, { signal: request.signal }).then(value => {
      if (!request.signal.aborted && isBrowserUser(userId) && sequence === changeSequence.current &&
          !inFlight.current && !Object.keys(pending.current).length) {
        setPreference({
          appearance: isAppearance(value.appearance) ? value.appearance : defaults.appearance,
          reading_size: isReadingSize(value.reading_size) ? value.reading_size : defaults.reading_size,
          sidebar_expanded: typeof value.sidebar_expanded === "boolean" ? value.sidebar_expanded : true,
        });
        setError("");
      }
    }).catch(() => {
      if (!request.signal.aborted) setError("Saved preferences could not be loaded. Current settings are available.");
    }).finally(() => {
      window.clearTimeout(timeout);
      if (!request.signal.aborted) setReady(true);
    });
    return () => {
      request.abort();
      window.clearTimeout(timeout);
    };
  }, [locked, persistent, userId]);

  useLayoutEffect(() => {
    if (!automatic || locked || typeof window.matchMedia !== "function") return;
    const media = window.matchMedia(systemScheme);
    const update = () => setDark(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [automatic, locked]);

  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.appearance = resolvedAppearance;
    root.dataset.reportReadingSize = locked ? defaults.reading_size : preference.reading_size;
    return () => {
      delete root.dataset.appearance;
      delete root.dataset.reportReadingSize;
    };
  }, [resolvedAppearance, preference.reading_size, locked]);

  async function save() {
    if (inFlight.current || !active.current || !isBrowserUser(userId)) return;
    inFlight.current = true;
    setSaving(true);
    setError("");
    setRetryable(false);
    try {
      // One write at a time for this account. Changes during a write are merged into the next patch.
      while (active.current && isBrowserUser(userId) && Object.keys(pending.current).length) {
        const patch = pending.current;
        pending.current = {};
        const controller = new AbortController();
        write.current = controller;
        try {
          await api<Preference>(endpoint, { method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(patch), signal: controller.signal });
        } catch {
          if (active.current) {
            pending.current = { ...patch, ...pending.current };
            setError("Preferences could not be saved. Your choices still apply in this session.");
            setRetryable(true);
          }
          break;
        }
      }
    } finally {
      write.current = null;
      inFlight.current = false;
      if (active.current) setSaving(false);
    }
  }

  function change(patch: Partial<Preference>) {
    changeSequence.current += 1;
    setPreference(current => ({ ...current, ...patch }));
    if (persistent) {
      pending.current = { ...pending.current, ...patch };
      void save();
    } else if (local && patch.reading_size) {
      try { localStorage.setItem(localKey, patch.reading_size); }
      catch { /* The current session retains the selection. */ }
    }
  }

  return <AppearanceContext.Provider value={{ surface: appearanceSurface(resolvedAppearance),
    preference, change, retry: () => void save(), saving, error, retryable, securityUrl }}>
    {ready ? children : <p className="preference-loading" role="status">Loading workspace preferences…</p>}
  </AppearanceContext.Provider>;
}

const labels = {
  "hematoxylin-light": "Hematoxylin Light", "hematoxylin-dark": "Hematoxylin Dark",
  "eosin-light": "Eosin Light", "eosin-dark": "Eosin Dark",
};

export function PersonalSettings({ close }: { close: () => void }) {
  const settings = useContext(AppearanceContext);
  if (!settings) return null;
  const { preference, change, retry, saving, error, retryable } = settings;
  const family = preference.appearance.startsWith("eosin") ? "eosin" : "hematoxylin";
  const automatic = preference.appearance.endsWith("-system");
  return <Modal title="Settings" close={close} size="settings-modal">
    <div className="modal-scroll form-stack">
      <fieldset className="appearance-choices">
        <legend>Appearance</legend>
        <div className="appearance-grid">
          {appearances.map(theme => <label key={theme} className="appearance-choice">
            <span className="appearance-sample" data-appearance={theme} aria-hidden="true">
              <span className="appearance-sample-nav" />
              <span className="appearance-sample-content"><i /><i /><b /></span>
            </span>
            <span><input type="radio" name="appearance" checked={preference.appearance === theme}
              onChange={() => change({ appearance: theme })} /> {labels[theme]}</span>
          </label>)}
        </div>
      </fieldset>
      <label className="appearance-system"><input type="checkbox" checked={automatic}
        onChange={event => change({ appearance: event.target.checked ? `${family}-system` :
          `${family}-${document.documentElement.dataset.appearance?.endsWith("-dark") ? "dark" : "light"}` })} />
        Follow system light or dark appearance</label>
      <Field label="Report reading size"><select value={preference.reading_size}
        onChange={event => { if (isReadingSize(event.target.value)) change({ reading_size: event.target.value }); }}>
        <option value="compact">Compact</option>
        <option value="comfortable">Comfortable (default)</option>
        <option value="large">Large</option>
        <option value="extra-large">Extra large</option>
      </select></Field>
      <p className="fine-print">Applies to the application interface. Clinical documents and print use their own typography.</p>
      <p className="reading-size-sample">I l 1 · O 0 · 1.25 mm</p>
      {settings.securityUrl && <a href={settings.securityUrl} target="_blank" rel="noopener noreferrer">Account security</a>}
      {saving && <p role="status" className="fine-print">Saving preferences…</p>}
      <ErrorText message={error} />
      {retryable && <button type="button" className="button secondary" onClick={retry}>Retry saving preferences</button>}
    </div>
    <footer className="modal-footer"><button type="button" className="button secondary" onClick={close}>Done</button></footer>
  </Modal>;
}
