import { useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Button } from "./actions";
import { PageHeader } from "./ApplicationShell";
import { destinationUrl } from "./navigation";
import { displayPatientDate } from "./patientRegistration";
import { administrativeSexLabels, primaryPatientIdentifier, type Draft } from "./report";
import { ReportStatusBadge } from "./ReportStatus";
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

export function ReportEditorHeader({ draft, status, openCases, contextOpen, toggleContext, actions }: {
  draft: Draft; status?: string | null; openCases: () => void; contextOpen: boolean; toggleContext: () => void; actions: ReactNode;
}) {
  return <div className="report-editor-header">
    <PageHeader title="Report editor" icon="file" current={draft.accession}
      parent={{ label: "Cases", href: destinationUrl({ page: "reports" }), open: openCases }}
      actions={<div className="report-header-actions">
        <ReportStatusBadge inline status={status ?? "draft"} />
        {actions}
        <Button size="compact" variant="outlined" icon={contextOpen ? "closeContext" : "openContext"}
          aria-expanded={contextOpen} aria-controls="report-context" onClick={toggleContext}>Patient &amp; case</Button>
      </div>}>
      {!contextOpen && <p className="report-patient-summary">
        <strong>{patientName(draft) || "Patient"}</strong>
        <span>{primaryPatientIdentifier(draft)?.value}</span>
        {draft.birthDate && <span>{displayPatientDate(draft.birthDate)}</span>}
      </p>}
    </PageHeader>
  </div>;
}

export function ReportOverflow({ discard, disabled }: { discard: () => void; disabled: boolean }) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  return <>
    <Button size="compact" variant="ghost" icon="more" aria-label="More report actions" popoverTarget={id}>More</Button>
    <div id={id} ref={panel} popover="auto" className="report-overflow"
      onToggle={event => {
        if (event.newState === "open") event.currentTarget.querySelector("button")?.focus({ preventScroll: true });
      }}>
      <Button size="compact" variant="contextual" disabled={disabled} onClick={() => {
        panel.current?.hidePopover();
        discard();
      }}>Discard working draft</Button>
    </div>
  </>;
}

export function ReportContext({ draft, open, openPatient, correctCase, persistent, readOnly, assignment }: {
  draft: Draft; open: boolean; openPatient?: () => void; correctCase: () => void;
  persistent: boolean; readOnly: boolean; assignment: ReactNode;
}) {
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
  return <aside id="report-context" className="report-context" aria-label="Patient and case context" hidden={!open}>
    {open && <>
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
