import { useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Button } from "./actions";
import { guardLink } from "./ApplicationShell";
import { destinationUrl } from "./navigation";
import { displayPatientDate } from "./patientRegistration";
import { administrativeSexLabels, primaryPatientIdentifier, type Draft } from "./report";
import { ReportStatusBadge } from "./ReportStatus";
import { Icon } from "./icons";
import "./reportWorkspace.css";

export function useReportContext(active: boolean, workspace: RefObject<HTMLElement | null>) {
  const [wide, setWide] = useState(false);
  const [choice, setChoice] = useState<boolean>();
  useLayoutEffect(() => {
    const element = workspace.current;
    if (!active || !element) {
      setChoice(undefined);
      return;
    }
    function measure() {
      if (!element) return;
      const style = getComputedStyle(element);
      const available = element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      setWide(available >= 54 * parseFloat(getComputedStyle(document.documentElement).fontSize));
    }
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [active, workspace]);
  const open = choice ?? wide;
  return { wide, open, toggle: () => setChoice(!open) };
}

function patientName(draft: Draft) {
  return [draft.givenNames, draft.familyName].filter(Boolean).join(" ");
}

export function ReportEditorHeader({ scope, draft, status, openCases, contextOpen, toggleContext, disabled, actions, overflow }: {
  scope: RefObject<HTMLDivElement | null>; draft: Draft; status?: string | null;
  openCases: () => void; contextOpen: boolean; toggleContext: () => void; disabled: boolean;
  actions: ReactNode; overflow: ReactNode;
}) {
  const identity = <>
    <strong>{patientName(draft) || "Patient"}</strong>
    <span>{primaryPatientIdentifier(draft)?.value}</span>
    {draft.birthDate && <span>{displayPatientDate(draft.birthDate)}</span>}
  </>;
  return <div ref={scope} className="report-editor-header">
    <div className="report-header-identity">
      <nav aria-label="Breadcrumb" className="shell-breadcrumb">
        <a href={destinationUrl({ page: "reports" })} onClick={event => guardLink(event, openCases)}>Cases</a>
        <Icon name="chevron" size="small" />
        <h1 aria-current="page">Report editor</h1>
      </nav>
      <span>{draft.accession}</span>
      <ReportStatusBadge inline status={status ?? "draft"} />
      <strong className="report-synthetic-notice">Synthetic data only.</strong>
    </div>
    {!contextOpen && <>
      <div className="report-patient-summary report-patient-inline">{identity}</div>
      <div className="report-patient-disclosure">
        <ReportHeaderPopover label="Patient identity">
          <div className="report-patient-summary" tabIndex={0}>{identity}</div>
        </ReportHeaderPopover>
      </div>
    </>}
    <div className="report-header-actions" inert={disabled}>
      {actions}
      {overflow && <ReportHeaderPopover label="More" more>{overflow}</ReportHeaderPopover>}
      <Button id="report-context-toggle" size="compact" variant="outlined" icon={contextOpen ? "closeContext" : "openContext"}
        aria-expanded={contextOpen} aria-controls="report-context" onClick={toggleContext}>Patient &amp; case</Button>
    </div>
  </div>;
}

function ReportHeaderPopover({ label, more, children }: { label: string; more?: boolean; children: ReactNode }) {
  const id = useId();
  return <>
    <Button size="compact" variant="ghost" icon={more ? "more" : undefined}
      aria-label={more ? "More report actions" : undefined} popoverTarget={id}>{label}</Button>
    <div id={id} popover="auto" className="report-overflow"
      onToggle={event => {
        if (event.newState === "open") event.currentTarget
          .querySelector<HTMLElement>("button:not(:disabled), select, [tabindex='0']")?.focus({ preventScroll: true });
      }}
      onClick={event => {
        if (event.target instanceof Element && event.target.closest("button")) event.currentTarget.hidePopover();
      }}
      onChange={event => {
        if (event.target instanceof HTMLSelectElement && event.target.value) event.currentTarget.hidePopover();
      }}>
      {children}
    </div>
  </>;
}

export function ReportContext({ draft, open, wide, close, openPatient, correctCase, persistent, readOnly, assignment }: {
  draft: Draft; open: boolean; wide: boolean; close: () => void; openPatient?: () => void; correctCase: () => void;
  persistent: boolean; readOnly: boolean; assignment: ReactNode;
}) {
  const panel = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (open && !wide) panel.current?.focus({ preventScroll: true });
  }, [open, wide]);

  function dismiss() {
    document.getElementById("report-context-toggle")?.focus();
    close();
  }
  const groups = [
    { title: "Patient information", fields: [
      ["Full patient name", patientName(draft)],
      ["Patient identifier", primaryPatientIdentifier(draft)?.value],
      ["Date of birth", displayPatientDate(draft.birthDate)],
      ["Sex (administrative)", draft.sex ? administrativeSexLabels[draft.sex] : ""],
    ], action: openPatient && <Button size="compact" variant="contextual" icon="openRecord" onClick={openPatient}>
      Open patient record
    </Button> },
    { title: "Case information", fields: [
      ["Accession number", draft.accession], ["Requesting service", draft.requestingService],
      ["Requesting physician", draft.requestingPhysician], ["Date received", displayPatientDate(draft.dateReceived ?? "")],
    ], action: <Button size="compact" variant="contextual" disabled={readOnly} onClick={correctCase}>
      {persistent ? "Correct case details" : "Edit case details"}
    </Button> },
  ];
  return <aside id="report-context" ref={panel} className="report-context" aria-label="Patient and case context"
    hidden={!open} tabIndex={open ? 0 : undefined} onKeyDown={event => {
      if (!wide && event.key === "Escape" && !event.defaultPrevented) {
        event.preventDefault();
        dismiss();
      }
    }}>
    {open && <>
      {!wide && <Button size="compact" variant="contextual" icon="closeContext" onClick={dismiss}>Close context</Button>}
      {groups.map(group => <section key={group.title} aria-label={group.title}>
        <h2>{group.title}</h2>
        <dl>{group.fields.map(([label, value]) => <div key={label}>
          <dt>{label}</dt><dd>{value || "\u2014"}</dd>
        </div>)}</dl>
        {group.action}
      </section>)}
      <section aria-label="Assignment">
        <h2>Assignment</h2>
        {assignment}
      </section>
    </>}
  </aside>;
}

export function ReportActionFooter({ status, children }: { status: ReactNode; children: ReactNode }) {
  const footer = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const element = footer.current;
    const scroller = element?.closest<HTMLElement>(".shell-workspace");
    if (!element || !scroller) return;
    const reserve = () => { scroller.style.scrollPaddingBlockEnd = `${element.offsetHeight}px`; };
    reserve();
    const observer = new ResizeObserver(reserve);
    observer.observe(element);
    return () => {
      observer.disconnect();
      scroller.style.removeProperty("scroll-padding-block-end");
    };
  }, []);
  return <footer ref={footer} className="report-action-footer" aria-label="Report actions">
    {status}
    <div className="report-footer-actions">{children}</div>
  </footer>;
}
