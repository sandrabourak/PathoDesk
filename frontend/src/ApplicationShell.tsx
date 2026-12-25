import { createContext, useContext, useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { Button, IconButton, IdentityTooltip, NavigationLink } from "./actions";
import { useAccess } from "./access";
import { Icon, type IconName } from "./icons";
import { Logo } from "./Logo";
import { destinationUrl, type Destination } from "./navigation";
import { ErrorText } from "./ui";
import { useWorkspaceSettings } from "./WorkspaceAppearance";
import "./applicationShell.css";

type SessionControls = {
  name: string;
  roles: string[];
  signOut: () => void;
  warning?: "idle" | "absolute";
  staySignedIn: () => void;
  error: string;
};
export const WorkspaceSession = createContext<SessionControls | null>(null);

type ShellDestination = Exclude<Destination, { id: string }>;
type Navigate = (route: ShellDestination) => void;
const expandedSidebarQuery = "(min-width: 1024px)";
type NavItem = { label: string; icon: IconName; route: ShellDestination; active: Destination["page"][] };
const home: NavItem = { label: "Home", icon: "home", route: { page: "home" }, active: ["home"] };
const patients: NavItem = { label: "Patients", icon: "patients", route: { page: "search" }, active: ["search", "patient"] };
const reports: NavItem = { label: "Reports", icon: "file", route: { page: "reports" }, active: ["reports", "report"] };
const administration: NavItem = { label: "Administration", icon: "administration",
  route: { page: "administration" }, active: ["administration", "development"] };

export function guardLink(event: MouseEvent<HTMLAnchorElement>, action?: () => void) {
  if (!action || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  action();
}

export function ApplicationShell({ route, navigate, openSettings, openTemplates, homeUtilities, reportHeader, editorNavigation = false, children }: {
  route: Destination;
  navigate?: Navigate;
  openSettings: () => void;
  openTemplates?: () => void;
  homeUtilities?: ReactNode;
  reportHeader?: ReactNode;
  editorNavigation?: boolean;
  children: ReactNode;
}) {
  const session = useContext(WorkspaceSession);
  const settings = useWorkspaceSettings();
  const access = useAccess();
  const [fallbackEnabled, setFallbackEnabled] = useState(true);
  const [editorEnabled, setEditorEnabled] = useState(false);
  const enabled = editorNavigation ? editorEnabled : settings?.preference.sidebar_expanded ?? fallbackEnabled;
  useEffect(() => {
    if (!editorNavigation) setEditorEnabled(false);
  }, [editorNavigation]);
  const [wide, setWide] = useState(() => matchMedia(expandedSidebarQuery).matches);
  useEffect(() => {
    const query = matchMedia(expandedSidebarQuery);
    function resize() {
      setWide(query.matches);
    }
    query.addEventListener("change", resize);
    return () => query.removeEventListener("change", resize);
  }, []);

  const state = !enabled ? "hidden" : wide ? "expanded" : "compact";
  const canSeePatients = access.can("patient.read");
  const canSeeReports = access.can("report.read") || (!canSeePatients && access.can("issued.read"));
  const canAdminister = access.managed && ["account.directory", "laboratory.read", "referral.manage", "audit.administrative"]
    .some(access.can);
  const registry: NavItem = { ...reports, label: "Cases", icon: "cases" };
  const internal = access.registry;
  const primary = [...(canSeePatients ? [home, patients] : []), ...(internal ? [registry] : canSeeReports ? [reports] : [])];
  const label = enabled ? "Hide sidebar" : "Show sidebar";
  const brand = canSeePatients ? home.route : canSeeReports ? reports.route : canAdminister ? administration.route : undefined;
  function setEnabled(value: boolean) {
    if (editorNavigation) setEditorEnabled(value);
    else if (settings) settings.change({ sidebar_expanded: value });
    else setFallbackEnabled(value);
  }
  function renderLink(item: NavItem, compact: boolean) {
    const isAdmin = item === administration;
    const external = isAdmin && !item.active.includes(route.page);
    const href = item === reports ? "/reports" : destinationUrl(item.route);
    const action = navigate && !isAdmin ? () => navigate(item.route) : undefined;
    return <NavigationLink key={item.label} icon={item.icon} compact={compact} label={item.label}
      current={item.active.includes(route.page)} link={{ href, target: external ? "_blank" : undefined,
        rel: external ? "noopener noreferrer" : undefined, onClick: event => guardLink(event, action) }} />;
  }
  function action(icon: IconName, text: string, handler: () => void, compact: boolean) {
    return compact
      ? <IconButton className="shell-nav-row" icon={icon} iconSize="inline" label={text} tooltipSide="right" onClick={handler} />
      : <Button className="shell-nav-row" variant="ghost" icon={icon} onClick={handler}>{text}</Button>;
  }
  function sidebar(compact: boolean) {
    const initials = session?.name.trim().split(/\s+/).slice(0, 2).map(part => Array.from(part)[0]).join("").toLocaleUpperCase();
    const roles = session?.roles.join(", ");
    const identity = [session?.name, roles].filter(Boolean).join(" · ");
    return <>
      <nav aria-label="Main navigation">
        {primary.map(item => renderLink(item, compact))}
        {openTemplates && access.can("template.use") && action("templates", "Templates", openTemplates, compact)}
        {canAdminister && renderLink(administration, compact)}
      </nav>
      <div className="shell-footer">
        {action("settings", "Settings", openSettings, compact)}
        {identity && (compact ? <IdentityTooltip label={identity} initials={initials ?? ""} />
          : <p className="shell-identity"><strong>{session?.name}</strong>{roles && <span>{roles}</span>}</p>)}
        {session && action("signOut", "Sign out", session.signOut, compact)}
      </div>
    </>;
  }
  return <div className="application-shell" data-sidebar={state}>
    <a className="shell-skip" href="#workspace" onClick={event => {
      const workspace = document.getElementById("workspace");
      if (workspace) { event.preventDefault(); workspace.focus(); }
    }}>Skip to main content</a>
    <header className="shell-header" data-report-editor={Boolean(reportHeader) || undefined}>
      <div className="shell-brand">
        <div className="shell-toggle-slot">
          <IconButton icon="sidebar" label={label} aria-expanded={enabled}
            className="shell-toggle" onClick={() => setEnabled(!enabled)} />
          {(reportHeader || state === "compact") && <div className="shell-compact-mark"><Logo variant="monogram" decorative /></div>}
        </div>
        {!reportHeader && state !== "compact" && (brand && (navigate || route.page !== brand.page)
          ? <a href={brand === reports.route ? "/reports" : destinationUrl(brand)} aria-label="PathoDesk"
            onClick={event => guardLink(event, navigate && brand.page !== "administration" ? () => navigate(brand) : undefined)}><Logo decorative /></a>
          : <Logo />)}
      </div>
      {reportHeader}
      {route.page === "home" && homeUtilities}
    </header>
    {enabled && <aside className="shell-sidebar">{sidebar(state === "compact")}</aside>}
    <div className="shell-workspace">
      {(session?.error || session?.warning || settings?.retryable) && <div className="shell-session">
        <ErrorText message={session?.error ?? ""} />
        {session?.warning && <div className="account-session-warning">
          <span role="status">{session.warning === "absolute" ? "Your session is ending soon. Save your work." :
            "The workspace will lock soon due to inactivity."}</span>
          {session.warning === "idle" && <Button size="compact" onClick={session.staySignedIn}>Stay signed in</Button>}
        </div>}
        {settings?.retryable && <div className="shell-preference-error" role="status">
          <span>{settings.error}</span><Button size="compact" onClick={settings.retry}>Retry saving preferences</Button>
        </div>}
      </div>}
      {children}
    </div>
  </div>;
}

export function PageHeader({ title, icon, parent, current, actions, children }: {
  title: string; icon: IconName; parent?: { label: string; href: string; open?: () => void };
  current?: string; actions?: ReactNode; children?: ReactNode;
}) {
  return <header className="workspace-heading shell-page-heading">
    <div>
      {parent && <nav aria-label="Breadcrumb" className="shell-breadcrumb">
        <a href={parent.href} onClick={event => guardLink(event, parent.open)}>{parent.label}</a>
        <Icon name="chevron" size="small" />
        <span aria-current="page">{current ?? title}</span>
      </nav>}
      <h1><Icon name={icon} size="inline" /> {title}</h1>
      {children}
    </div>
    {actions}
  </header>;
}
