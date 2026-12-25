import { useAccess } from "./access";
import { useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api, errorMessage, post } from "./api";
import { restoreDraft } from "./draftSerialization";
import { reportPath, type AuthorizedReportDocument } from "./persistence";
import { administrativeSexLabels, optionalFindings, primaryPatientIdentifier, reportSnapshot, sectionNames, type Draft, type ReportSnapshot } from "./report";
import { ErrorText, Modal } from "./ui";
import { revisionDocuments } from "./ReportRevision";
import "./reportDocument.css";

const hospital = {
  name: "Example Hospital",
  department: "Department of Pathology",
  institute: "Institute of Pathology",
  address: ["123 Example Street", "00000 Example City"],
  telephone: "+00 000 000000",
  fax: "+00 000 000001",
  email: "pathology@example.org",
};
const documentTitle = "Surgical Pathology Report";

function dateLabel(value?: string | null) {
  return value?.slice(0, 10).split("-").reverse().join("/");
}

function Detail({ label, value }: { label: string; value?: string | null }) {
  return value ? <div><dt>{label}</dt><dd>{value}</dd></div> : null;
}

function ClinicalSection({ title, text, caseWide = false }: { title: string; text?: string | null; caseWide?: boolean }) {
  if (text == null) return null;
  return <section className="document-section">
    <h3>{title}{caseWide && " (case-wide)"}</h3>
    <p className="document-clinical-text">{text}</p>
  </section>;
}

function ReportDocument({ report, generated, authorized, supplementary, carried, children }: {
  report: ReportSnapshot; generated: string; authorized?: AuthorizedReportDocument; supplementary?: string; children?: ReactNode;
  carried?: { number: number; text: string }[];
}) {
  const { patient } = report;
  const selectedCase = patient.cases.find(item => item.id === report.case_id)!;
  const findings = new Map(report.specimen_findings.map(item => [item.specimen_id, item]));
  const patientName = [patient.family_name.trim(), patient.given_names.trim()].filter(Boolean).join(", ");
  const date = dateLabel(report.report_date);
  const letterhead = authorized?.letterhead ?? hospital;
  const authorizationDate = (value: string) => new Intl.DateTimeFormat("en-GB", {
    timeZone: authorized?.letterhead.timezone, day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZoneName: "short",
  }).format(new Date(value));
  const revision = authorized?.revision_metadata;
  const active = authorized?.clinical_authorization ?? (authorized ? {
    name: report.reporting_pathologist, title: report.pathologist_title, authorized_at: authorized.authorized_at,
  } : undefined);
  const clinical = <ClinicalSection title="Clinical information" text={report.clinical_information} caseWide />;
  return <article className="report-preview">
    <header className="document-letterhead">
      <div><strong>{letterhead.name}</strong>{!authorized && <div>{hospital.department}</div>}
        {letterhead.institute && <div>{letterhead.institute}</div>}</div>
      <address>{letterhead.address.map((line, index) => <div key={index}>{line}</div>)}
        {letterhead.telephone && <div>Telephone: {letterhead.telephone}</div>}
        {letterhead.fax && <div>Fax: {letterhead.fax}</div>}
        {letterhead.email && <div>Email: {letterhead.email}</div>}
      </address>
    </header>
    <h1>{documentTitle}</h1>
    {!authorized && <p className="document-draft">NON-FINAL</p>}
    {revision && <p className="document-draft">{revision.revision_type === "amendment" ? "AMENDED REPORT" : "REPORT WITH ADDENDUM"}</p>}
    {authorized?.superseded && <p className="document-draft">SUPERSEDED VERSION</p>}
    {authorized?.correction_issued && <p>A corrected report has been issued.</p>}
    {authorized?.urgent_warning && <p className="document-draft" role="alert">{authorized.urgent_warning}</p>}
    <div className="document-information">
      <dl>
        <Detail label="Patient name" value={patientName} />
        <Detail label="Patient identifier" value={primaryPatientIdentifier(patient)?.value} />
        <Detail label="Date of birth" value={dateLabel(patient.birth_date)} />
        <Detail label="Sex (administrative)" value={patient.administrative_gender === null ? null : administrativeSexLabels[patient.administrative_gender]} />
      </dl>
      <dl>
        <Detail label="Accession number" value={selectedCase.accession_number} />
        <Detail label="Report version" value={authorized?.version_number?.toString()} />
        {revision?.revision_type === "amendment" && <Detail label="Supersedes version" value={authorized?.previous_version_number?.toString()} />}
        <Detail label="Requesting service" value={selectedCase.requesting_service} />
        <Detail label="Requesting physician" value={selectedCase.requesting_physician} />
        <Detail label="Date received" value={dateLabel(selectedCase.date_received)} />
        <Detail label="Clinical report date" value={date} />
        {!authorized && <Detail label="Draft generation date" value={generated} />}
      </dl>
    </div>
    <ClinicalSection title="Diagnosis" text={report.diagnosis} />
    {clinical}
    {selectedCase.specimens.map(specimen => {
      const sections = findings.get(specimen.id);
      return <section key={specimen.id} className="document-specimen">
        <header>
          <h2>Specimen {specimen.identifier} — {specimen.specimen_name
            || [specimen.specimen_type, specimen.anatomical_source].filter(Boolean).join(" · ")}</h2>
          {specimen.collection_date && <p>Collection date: {dateLabel(specimen.collection_date)}</p>}
          {specimen.fixative_preservation && <p>Fixative / preservation: {specimen.fixative_preservation}</p>}
        </header>
        <ClinicalSection title="Gross description" text={sections?.gross_description} />
        <ClinicalSection title="Microscopic description" text={sections?.microscopic_description} />
        {optionalFindings.map(section =>
          <ClinicalSection key={section} title={sectionNames[section]} text={sections?.[section]} />)}
      </section>;
    })}
    <ClinicalSection title="Comment" text={report.comments} caseWide />
    {supplementary && <ClinicalSection title="Supplementary findings" text={supplementary} />}
    {authorized?.carried_findings ? authorized.carried_findings.map(item => <section key={item.number} className="document-section">
      <ClinicalSection title={`Supplementary findings (from Addendum ${item.number})`} text={item.text} />
      <p>Historical attribution: {item.name} · {authorizationDate(item.authorized_at)}</p>
    </section>) : carried?.map(item =>
      <ClinicalSection key={item.number} title={`Supplementary findings (from Addendum ${item.number})`} text={item.text} />)}
    {revision?.revision_type === "amendment" && <>
      <ClinicalSection title="Reason for amendment" text={revision.reason} />
      {authorized?.original_authorization && <section className="document-section">
        <h3>Original authorization (historical)</h3>
        <p>{authorized.original_authorization.name} · {authorizationDate(authorized.original_authorization.authorized_at)}</p>
      </section>}
    </>}
    <section className="document-authorization">
      <h2>Authorization</h2>
      <dl>
        <Detail label={authorized ? "Authorizing pathologist" : "Reporting pathologist"} value={active?.name ?? report.reporting_pathologist} />
        <Detail label="Professional title" value={active?.title ?? report.pathologist_title} />
        {active ? <Detail label="Authorized on" value={authorizationDate(active.authorized_at)} /> :
          <Detail label="Signature or authorization" value="Unsigned draft" />}
      </dl>
    </section>
    {authorized?.addenda?.map(item => <section key={item.number} className="document-authorization">
      <h2>Addendum {item.number}</h2>
      <ClinicalSection title="Supplementary findings" text={item.text} />
      <ClinicalSection title="Reason for addendum" text={item.reason} />
      <dl><Detail label="Addendum authorizing pathologist" value={item.name} />
        <Detail label="Professional title" value={item.title} />
        <Detail label="Authorized on" value={authorizationDate(item.authorized_at)} /></dl>
    </section>)}
    {children}
  </article>;
}

// Encode every character so report identifiers cannot alter the printed CSS.
function printString(value: string) {
  return `"${Array.from(value, char => `\\${char.codePointAt(0)!.toString(16)} `).join("")}"`;
}

export function ReportPreview({ draft, close, persistent = false, finalized = false, versionId }: {
  draft: Draft; close: (failure?: unknown) => void; persistent?: boolean; finalized?: boolean; versionId?: string;
}) {
  const { available } = useAccess();
  const [result, setResult] = useState<{ source: Draft; report: ReportSnapshot; authorized?: AuthorizedReportDocument; supplementary?: string;
    carried?: { number: number; text: string }[] } |
    { source: Draft; error: string; cause?: unknown } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const [generated] = useState(() => new Intl.DateTimeFormat("en-GB").format(new Date()));
  const current = result?.source === draft ? result : null;
  const report = current && "report" in current ? current.report : null;
  const authorized = current && "report" in current ? current.authorized : undefined;
  const supplementary = current && "report" in current ? current.supplementary : undefined;
  const carried = current && "report" in current ? current.carried : undefined;
  const error = current && "error" in current ? current.error : "";
  const institution = authorized?.letterhead.name ?? `${hospital.name} — ${hospital.department}`;
  const identifier = `Patient identifier: ${report ? primaryPatientIdentifier(report.patient)?.value ?? "" : ""}`;
  useEffect(() => {
    const controller = new AbortController();
    if (finalized) {
      (versionId ? revisionDocuments(draft.reportId, versionId, "preview") :
        api<AuthorizedReportDocument>(`${reportPath(draft.reportId)}/finalized?intent=preview`, { signal: controller.signal }))
        .then(document => {
          if (!controller.signal.aborted)
            setResult({ source: draft, report: reportSnapshot(restoreDraft(document.draft)), authorized: document });
        })
        .catch(cause => { if (!controller.signal.aborted) setResult({ source: draft, cause, error: errorMessage(cause) }); });
      return () => controller.abort();
    }
    const path = persistent ? `/persistent/reports/${draft.reportId}/preview` : "/reports/validate";
    post<{ valid: true; report: ReportSnapshot; supplementary_findings?: string; carried_findings?: { number: number; text: string }[] }>(path, reportSnapshot(draft), controller.signal)
      .then(({ valid, report, supplementary_findings, carried_findings }) => {
        if (controller.signal.aborted) return;
        if (valid !== true || !report) throw new Error("The local API did not return a validated report.");
        setResult({ source: draft, report, supplementary: supplementary_findings, carried: carried_findings });
      })
      .catch(cause => { if (!controller.signal.aborted) setResult({ source: draft, cause, error: errorMessage(cause) }); });
    return () => controller.abort();
  }, [draft, persistent, finalized, versionId]);
  useEffect(() => {
    const previous = document.title;
    document.title = documentTitle;
    return () => { document.title = previous; };
  }, []);

  const accession = report?.patient.cases.find(item => item.id === report.case_id)?.accession_number ?? draft.accession;
  const dismiss = () => close(current && "error" in current ? current.cause : undefined);
  return <Modal title="Report preview" subtitle={accession} close={dismiss} size="report-preview-modal">
    <div className="modal-scroll document-viewport">
      {report ? <ReportDocument report={report} generated={generated} authorized={authorized} supplementary={supplementary} carried={carried}>
        <footer className="document-footer"><span>{institution}</span><span>{identifier}</span></footer>
      </ReportDocument> : error ? <ErrorText message={error} /> : <p role="status">Validating draft and preparing preview…</p>}
    </div>
    <footer className="modal-footer">
      <button className="button secondary" onClick={dismiss}>Back to report</button>
      <ErrorText message={exportError} />
      <button className="button primary" disabled={!report || !available || exporting} onClick={() => {
        if (!report) return;
        if (!persistent) { window.print(); return; }
        setExportError("");
        setExporting(true);
        const recording = authorized ? revisionDocuments(draft.reportId, authorized.version_id, "export",
          !!authorized.superseded, !!authorized.urgent_warning)
          : post<void>(`/persistent/reports/${draft.reportId}/export`, {});
        void recording.then(fresh => {
          if (authorized && fresh && fresh.urgent_warning !== authorized.urgent_warning) {
            setResult({ source: draft, report, authorized: fresh });
            setExportError("The warning on this document changed. Review it before printing.");
            return;
          }
          window.print();
        }).catch(async cause => {
          if (authorized) {
            const fresh = await revisionDocuments(draft.reportId, authorized.version_id).catch(() => undefined);
            if (fresh && (fresh.superseded !== authorized.superseded || fresh.urgent_warning !== authorized.urgent_warning)) {
              setResult({ source: draft, report, authorized: fresh });
              setExportError(fresh.superseded !== authorized.superseded ?
                "A newer report has been issued. Review this superseded document before printing." :
                "The warning on this document changed. Review it before printing.");
              return;
            }
          }
          setExportError(errorMessage(cause));
        }).finally(() => setExporting(false));
      }}>Print / Save PDF</button>
    </footer>
    {report && available && createPortal(<div className="report-print">
      <style>{`@media print { @page pathology {
        @bottom-left { content: ${printString(`${institution}\n${identifier}`)}; white-space: pre; }
      } }`}</style>
      <ReportDocument report={report} generated={generated} authorized={authorized} supplementary={supplementary} carried={carried} />
    </div>, document.body)}
  </Modal>;
}
