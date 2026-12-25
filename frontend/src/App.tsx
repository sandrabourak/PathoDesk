import { InlineFeedback, NotificationProvider, OperationStatus, useSuccessNotification } from "./feedback";
import { focusFieldForValidation } from "./fieldFocus";
import { useAccess } from "./access";
import { ResizableTextarea } from "./ResizableTextarea";
import { Button, IconButton } from "./actions";
import { shortcuts, useShortcut } from "./shortcuts";
import { PersonalSettings } from "./WorkspaceAppearance";
import { ReferralFields, caseFormValues } from "./ReferralFields";
import { CaseAssignment } from "./ClinicalAccess";
import { ReportHistory } from "./ReportHistory";
import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, errorMessage, isBrowserUser, post, put } from "./api";
import { acquireLease, casePageSize, patientCases, persistentPatient, persistentPath, readDraft, releaseLease, renewLease, reportPath, uncertainWrite,
  storageMode, type Assignment, type AuthorizedReportDocument, type Lease, type PersistentCase, type PersistentDraft, type ReportAccess, type StorageMode } from "./persistence";
import {
  blankSpecimen, changeDraftSpecimen, commitTemplate, laboratoryIdentifierSystem, sectionContributions, sectionNames, sectionText,
  hasSpecimenFindings, normalizedSpecimenName, optionalFindings,
  reportTextOrNull, specimenIdentityChanged, updateSection,
  type Draft, type OptionalFinding, type Section, type Specimen, type SpecimenIdentity, type SpecimenName,
} from "./report";
import { TemplateDialog, type TemplateSummary } from "./TemplateDialog";
import { SearchableField, SpecimenNameField } from "./SpecimenNameField";
import { SpecimenList, SpecimenActions, specimenLabel, type SpecimenAction } from "./SpecimenList";
import { DecisionContext, DecisionDialog, ErrorText, Field, Icon, Modal, useDecision, type Decision } from "./ui";
import { destination, destinationUrl, useNavigation, type Destination } from "./navigation";
import { CasesRegistry } from "./CasesRegistry";
import { RecentReports, type RecentAccess } from "./RecentReports";
import { ApplicationShell, PageHeader } from "./ApplicationShell";
import { ReportPreview } from "./ReportPreview";
import { ReportActionFooter, ReportContext, ReportEditorHeader, useReportContext } from "./ReportWorkspace";
import { ReportStatusBadge } from "./ReportStatus";
import { SensitiveActionError } from "./FreshAuthentication";
import { ReportRevisionFollowup, StartReportRevision, revisionDocuments, type CanonicalRevisionReview, type FollowupMode, type RevisionFollowup } from "./ReportRevision";
import type { RevisionKind, RevisionMetadata } from "./persistence";
import { restoreDraft, serializeDraft } from "./draftSerialization";
import { PatientForm, PatientRecordView, PatientSearch, patientName, type PatientRecord, type ReportSummary, type StoredReport } from "./Patients";
import type { RegistrationSuggestion } from "./patientRegistration";

type EditorModal = "pickPatient" | "new" | "register" | "editPatient" | "specimen" | "preview" | "savedPreview" | "library" | "settings"
  | "correctCase" | "registerSpecimen" | "directSpecimen" | "correctSpecimen" | "discardDraft" | "finalize" | null;
const requestingServices = [
  "Gastroenterology", "General Surgery", "Visceral Surgery", "Internal Medicine", "Dermatology", "Gynecology",
  "Urology", "Oncology", "Hematology", "Pulmonology", "Ear, Nose and Throat", "Other",
];
const preservationOptions = [
  "10% neutral buffered formalin", "Formalin (unspecified)", "Fresh / unfixed", "Alcohol-based fixative",
  "Bouin solution", "Michel transport medium", "Glutaraldehyde", "Saline", "Other",
].map(name => ({ name }));

type DraftEditor = (edit: (draft: Draft) => Draft) => void;

function NewReport({ close, create, pending, error, patient, persistent, uncertain, reviewCases, reviewedCases, acknowledge, open }: {
  close: () => void; create: (data: object) => void; pending: boolean; error: string; patient: PatientRecord;
  persistent: boolean; uncertain: boolean; reviewCases: () => void;
  reviewedCases?: ReportSummary[]; acknowledge: () => void; open: (id: string) => void;
}) {
  const requestId = useRef(crypto.randomUUID());
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    if (!pending && !uncertain) create(persistent ? caseFormValues(event.currentTarget)
      : { ...values, patient_id: patient.id, request_id: requestId.current });
  }
  return <Modal title="New case" subtitle={patientName(patient)} close={close} size="small-modal">
    <form onSubmit={submit}>
      <div className="modal-scroll form-stack">
        {persistent ? <>
          <Field label="Date received"><input autoFocus type="date" name="date_received" required /></Field>
          <Field label="Requesting service"><input name="requesting_service" /></Field>
          <ReferralFields />
          <Field label="External accession"><input name="external_accession" /></Field>
          <Field label="Supplied clinical information"><textarea name="clinical_information" maxLength={12000} /></Field>
        </> : <>
          <Field label="Case identifier or accession number"><input autoFocus name="accession_number" autoComplete="off" required /></Field>
          <Field label="Initial specimen identifier"><input name="specimen_identifier" autoComplete="off" required /></Field>
        </>}
        <ErrorText message={error} />
        {uncertain && reviewedCases && <>
          <p>Review the latest registered cases against the submitted details.</p>
          <ul>{reviewedCases.map(item => <li key={item.id}><button type="button" className="button secondary"
            disabled={pending} onClick={() => open(item.id)}>Open report {item.accession_number}</button></li>)}</ul>
          {!reviewedCases.length && <p>No registered cases were found.</p>}
          <button type="button" className="button secondary" disabled={pending} onClick={acknowledge}>
            I reviewed the cases and need another registration attempt
          </button>
        </>}
      </div>
      <footer className="modal-footer">
        <button className="button secondary" type="button" onClick={close}>Cancel</button>
        {uncertain ? <button className="button primary" type="button" disabled={pending} onClick={reviewCases}>Review registered cases</button>
          : <button className="button primary" disabled={pending}>{pending ? "Creating…" : "Create"}</button>}
      </footer>
    </form>
  </Modal>;
}

function AddSpecimen({ close, add, specimens }: {
  close: () => void; add: (specimen: Specimen) => void; specimens: Specimen[];
}) {
  const [identifier, setIdentifier] = useState("");
  const [error, setError] = useState("");
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const label = identifier.trim();
    if (!label) { setError("Enter a specimen identifier."); return; }
    if (specimens.some(item => item.identifier.trim() === label)) {
      setError("This specimen identifier is already in the case."); return;
    }
    add(blankSpecimen(crypto.randomUUID(), label));
  }
  return <Modal title="Add specimen" close={close} size="small-modal">
    <form onSubmit={submit}>
      <div className="modal-scroll form-stack">
        <Field label="New specimen identifier"><input autoFocus required autoComplete="off"
          value={identifier} onChange={event => { setIdentifier(event.target.value); setError(""); }} /></Field>
        <ErrorText message={error} />
      </div>
      <footer className="modal-footer">
        <button className="button secondary" type="button" onClick={close}>Cancel</button>
        <button className="button primary">Add specimen</button>
      </footer>
    </form>
  </Modal>;
}

function PersistentSpecimenForm({ specimen, catalog, correction, pending, error, close, submit, recovery }: {
  specimen?: Specimen; catalog: SpecimenName[]; correction: boolean; pending: boolean; error: string;
  close: () => void; submit: (metadata: object) => void;
  recovery?: React.ReactNode;
}) {
  const [identity, setIdentity] = useState<SpecimenIdentity>({
    specimen_name: specimen?.specimen_name ?? "", template_specimen_name: specimen?.template_specimen_name ?? null,
    specimen_type: specimen?.specimen_type ?? null, anatomical_source: specimen?.anatomical_source ?? null,
  });
  return <Modal title={correction ? "Correct specimen details" : "Register specimen"} close={close} size="small-modal">
    <form onSubmit={event => {
      event.preventDefault();
      const details = Object.fromEntries([...new FormData(event.currentTarget).entries()].map(([key, value]) => [key, value || null]));
      if (!pending && !recovery) submit({ ...details, ...identity });
    }}>
      <div className="modal-scroll form-stack">
        <SpecimenNameField value={identity.specimen_name} catalog={catalog}
          onEdit={name => setIdentity(previous => normalizedSpecimenName(name) === normalizedSpecimenName(previous.specimen_name)
            ? { ...previous, specimen_name: name }
            : { specimen_name: name, template_specimen_name: null, specimen_type: null, anatomical_source: null })}
          onSelect={entry => setIdentity({ specimen_name: entry.name, template_specimen_name: entry.name,
            specimen_type: entry.specimen_type, anatomical_source: entry.anatomical_source })} />
        <Field label="Collection date"><input name="collection_date" type="date" defaultValue={specimen?.collection_date} /></Field>
        <Field label="Fixative / preservation"><input name="fixative_preservation" defaultValue={specimen?.fixative_preservation ?? ""} /></Field>
        {!correction && <Field label="External specimen identifier"><input name="external_identifier" /></Field>}
        <details><summary>Prenatal collection exception</summary>
          <Field label="Reason for prenatal collection"><textarea name="prenatal_reason" rows={2} /></Field>
        </details>
        <ErrorText message={error} />
        {recovery}
      </div>
      <footer className="modal-footer"><button type="button" className="button secondary" onClick={close}>Cancel</button>
        <button className="button primary" disabled={pending || Boolean(recovery)}>{correction ? "Save correction" : "Register specimen"}</button></footer>
    </form>
  </Modal>;
}

function TemplateLibrary({ close }: { close: () => void }) {
  const [templates, setTemplates] = useState<TemplateSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<TemplateSummary[]>("/templates", { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setTemplates(data);
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)); });
    return () => controller.abort();
  }, []);
  return <Modal title="Template library" subtitle="Read-only educational templates" close={close} size="preview-modal">
    <div className="modal-scroll">
      <ErrorText message={error} />
      {!templates && !error && <p role="status">Loading templates…</p>}
      {templates?.map(template => <article className="library-entry" key={template.id}>
        <Icon name="template" /><div><h3>{template.label}</h3>
          <p>{sectionNames[template.section]} · Version {template.version}</p>
          <p>{template.applicability.specimen_types.join(", ")} · {template.clinical_review_status}</p></div>
      </article>)}
    </div>
    <footer className="modal-footer"><button className="button secondary" onClick={close}>Close library</button></footer>
  </Modal>;
}

type SpecimenFocus = { id: string; field: string };

function SpecimenWorkspace({ draft, selected, focusRequest, select, update, add, catalog, onSpecimenAction, children,
  persistent, registered, registerSpecimen, correctSpecimen, reorder, readOnly }: {
  focusRequest?: SpecimenFocus;
  draft: Draft; selected?: Specimen; select: (id: string) => void; update: DraftEditor; add: () => void;
  onSpecimenAction: (id: string, action: SpecimenAction) => void;
  catalog: SpecimenName[]; children: ReactNode;
  persistent: boolean; registered: boolean; readOnly: boolean; registerSpecimen?: () => void;
  correctSpecimen?: () => void; reorder?: (direction: number) => void;
}) {
  const decide = useDecision();
  async function changeIdentity(identity: SpecimenIdentity) {
    if (!selected) return;
    const needsReview = specimenIdentityChanged(selected, identity) && hasSpecimenFindings(draft, selected);
    if (needsReview && await decide({ title: "Change specimen identity",
      message: "Changing the specimen name may affect the applicability of its existing findings and templates.",
      actions: [{ label: "Keep findings for review", value: "continue" }],
    }) !== "continue") return;
    if (selected.specimen_name === identity.specimen_name && !specimenIdentityChanged(selected, identity)) return;
    updateSpecimen({ ...identity, findingsReviewRequired: needsReview || selected.findingsReviewRequired });
  }

  function updateSpecimen(fields: Partial<Omit<Specimen, "id" | "sections">>) {
    update(previous => {
      const current = previous.specimens.find(item => item.id === selected?.id);
      if (!current) return previous;
      const next = { ...current, ...fields };
      const diagnosisAffected = specimenIdentityChanged(current, next) || current.identifier.trim() !== next.identifier.trim();
      return {
        ...previous,
        diagnosisReviewRequired: previous.diagnosisReviewRequired ||
          (diagnosisAffected && reportTextOrNull(previous.sections.diagnosis) !== null),
        specimens: previous.specimens.map(item => item === current ? next : item),
      };
    });
  }
  const detailsId = useId();
  const [expanded, setExpanded] = useState(false);
  useLayoutEffect(() => {
    if (!focusRequest || focusRequest.id !== selected?.id) {
      setExpanded(false);
      return;
    }
    setExpanded(true);
    const frame = requestAnimationFrame(() => {
      const details = document.getElementById(detailsId);
      const field = details?.querySelector<HTMLInputElement>(`[name="${focusRequest.field}"]`) ??
        (focusRequest.field === "specimen_name" ? details?.querySelector<HTMLInputElement>(".specimen-name-field input") : null);
      const correction = details?.querySelector<HTMLButtonElement>("button[data-correction]:enabled");
      focusFieldForValidation((registered ? correction : field) ??
        details?.querySelector<HTMLElement>("button[data-registration]:enabled") ?? field ?? undefined);
    });
    return () => cancelAnimationFrame(frame);
  }, [selected?.id, draft.reportId, focusRequest, detailsId]);
  const name = selected?.specimen_name.trim();
  const summary = [selected?.specimen_type?.trim(), selected?.fixative_preservation?.trim()]
    .filter(value => value && value !== name).join(" \u00b7 ");
  return <section className="specimen-workspace" aria-label="Specimens">
      <h2 className="visually-hidden">Specimens</h2>
      <SpecimenList specimens={draft.specimens} selectedId={selected?.id} select={select} add={add} readOnly={readOnly} />
      {selected && <div className="specimen-canvas" id="active-specimen-canvas" role="group" aria-labelledby="specimen-heading">
        <div className="specimen-identity">
          <h3 id="specimen-heading">
            <strong>{selected.identifier.trim() || "(unlabelled)"}</strong>
            <span>{name || "Specimen name pending"}{summary && <small>{summary}</small>}</span>
          </h3>
          <IconButton icon="dropdown" size="compact" label={expanded ? "Hide specimen details" : "Show specimen details"}
            aria-controls={detailsId} aria-expanded={expanded} onClick={() => setExpanded(!expanded)} />
          {!readOnly && <SpecimenActions key={draft.reportId + selected.id} specimen={selected}
            onAction={action => onSpecimenAction(selected.id, action)} />}
        </div>
        {selected.findingsReviewRequired && <div>
          <p className="fine-print" role="status">Review retained findings for {specimenLabel(selected)}.</p>
          <button type="button" className="button secondary compact"
            disabled={readOnly} onClick={() => updateSpecimen({ findingsReviewRequired: false })}>Acknowledge review</button>
        </div>}
        {!expanded && !readOnly && (registerSpecimen || !name || !selected.identifier.trim()) &&
          <Button size="compact" variant="contextual" onClick={() => setExpanded(true)}>
            {registerSpecimen ? "Review details to register specimen" : "Review incomplete specimen details"}
          </Button>}
        <div id={detailsId} hidden={!expanded} className="specimen-details form-stack" data-field-density="compact"
          onInvalidCapture={event => {
            const field = event.target as HTMLElement;
            setExpanded(true);
            requestAnimationFrame(() => field.focus());
          }}>
        <div className="field-pair">
          <Field label="Specimen identifier"><input name="identifier" value={selected.identifier} readOnly={persistent || readOnly}
            onChange={event => updateSpecimen({ identifier: event.target.value })} /></Field>
          <Field label="Collection date"><input type="date" name="collection_date" value={selected.collection_date} readOnly={registered || readOnly}
            onChange={event => updateSpecimen({ collection_date: event.target.value })} /></Field>
        </div>
        {registered || readOnly ? <Field label="Specimen name"><input name="specimen_name" readOnly value={selected.specimen_name} /></Field>
          : <SpecimenNameField key={selected.id} value={selected.specimen_name} catalog={catalog}
          onEdit={name => {
            const sameName = normalizedSpecimenName(name) === normalizedSpecimenName(selected.specimen_name);
            changeIdentity({ specimen_name: name, template_specimen_name: sameName ? selected.template_specimen_name : null,
              specimen_type: sameName ? selected.specimen_type : null,
              anatomical_source: sameName ? selected.anatomical_source : null });
          }}
          onSelect={entry => changeIdentity({ specimen_name: entry.name, template_specimen_name: entry.name,
            specimen_type: entry.specimen_type, anatomical_source: entry.anatomical_source })} />}
        {registered || readOnly ? <Field label="Fixative / preservation"><input name="fixative_preservation" readOnly value={selected.fixative_preservation ?? ""} /></Field>
          : <SearchableField key={`preservation-${selected.id}`} label="Fixative / preservation"
          inputName="fixative_preservation" suggestionsLabel="Preservation suggestions" value={selected.fixative_preservation ?? ""} catalog={preservationOptions}
          onEdit={name => updateSpecimen({ fixative_preservation: name })}
          onSelect={entry => updateSpecimen({ fixative_preservation: entry.name })} />}
        {registerSpecimen && <button className="button secondary" data-registration disabled={readOnly} onClick={registerSpecimen}>Register this specimen</button>}
        {correctSpecimen && <button className="button secondary" disabled={readOnly} data-correction onClick={correctSpecimen}>Correct specimen details</button>}
        {reorder && <div className="workspace-actions"><button className="button secondary" disabled={readOnly} onClick={() => reorder(-1)}>Move earlier</button>
          <button className="button secondary" disabled={readOnly} onClick={() => reorder(1)}>Move later</button></div>}
        </div>
        {children}
      </div>}
  </section>;
}

function SectionField({ section, value, change, openTemplate, onRemove, placeholder, readOnly, resizeContext }: {
  section: Section; value: string; change: (value: string) => void; openTemplate?: () => void;
  onRemove?: () => void; placeholder?: string; readOnly?: boolean; resizeContext?: string;
}) {
  const id = useId();
  const name = sectionNames[section];
  const Heading = section === "diagnosis" || section === "clinical_information" ? "h3" : "h4";
  return <div className="report-field" data-section={section}>
    <div className="report-field-heading">
      <Heading><label htmlFor={id}>{name}</label></Heading>
      {(openTemplate || onRemove) && <div className="report-field-actions">
        {onRemove && <button className="button report-section-toggle" type="button"
          aria-label={`Remove ${name.toLowerCase()} section`} disabled={readOnly} onClick={onRemove}>Remove</button>}
        {openTemplate && <IconButton className="template-trigger" icon="template"
          label={`Open templates for ${name}`}
          disabled={readOnly} onClick={openTemplate} />}
      </div>}
    </div>
    <ResizableTextarea id={id} resizeContext={resizeContext}
      rows={section === "gross_description" || section === "microscopic_description" ? 4 :
        section === "diagnosis" || section === "clinical_information" ? 3 : 2}
      placeholder={placeholder ?? `Enter ${name.toLowerCase()}…`} value={value} readOnly={readOnly}
      onChange={event => change(event.target.value)} />
  </div>;
}

function OptionalFindingField({ specimen, section, update, openTemplate, hasSavedForm, readOnly }: {
  specimen: Specimen; section: OptionalFinding; update: DraftEditor; openTemplate?: () => void; hasSavedForm: boolean; readOnly: boolean;
}) {
  const decide = useDecision();
  const { id: specimenId } = specimen;
  const value = specimen.sections[section] ?? "";
  const name = sectionNames[section];
  const expanded = specimen.expandedFindings?.includes(section);

  function setExpanded(draft: Draft, visible: boolean): Draft {
    return { ...draft, specimens: draft.specimens.map(item => {
      if (item.id !== specimenId) return item;
      const active = (item.expandedFindings ?? []).filter(entry => entry !== section);
      return { ...item, expandedFindings: visible ? [...active, section] : active };
    }) };
  }

  async function remove() {
    if ((value.trim() || hasSavedForm) && await decide({ title: `Remove ${name.toLowerCase()}`,
      message: "Remove the findings and saved template forms for this section?",
      actions: [{ label: "Remove section", value: "remove", destructive: true }],
    }) !== "remove") return;
    update(previous => ({
      ...setExpanded(updateSection(previous, specimenId, section, ""), false),
      templateContributions: previous.templateContributions.filter(item =>
        item.owner.scope !== "specimen" || item.owner.specimenId !== specimenId || item.section !== section),
    }));
  }

  return expanded || value
    ? <SectionField section={section} value={value} readOnly={readOnly} resizeContext={specimenId} openTemplate={openTemplate} onRemove={remove}
      placeholder={section === "immunohistochemistry" ? "Enter immunohistochemical findings..." : `Enter ${name.toLowerCase()} findings...`}
      change={text => update(previous => setExpanded(updateSection(previous, specimenId, section, text), true))} />
    : <button className="button report-section-toggle" type="button" disabled={readOnly} onClick={() => update(previous => setExpanded(previous, true))}>
      <Icon name="plus" size={16} /> Add {name.toLowerCase()}
    </button>;
}

function ReportEditor({ draft, selected, update, onTemplate, acknowledgeDiagnosis, readOnly, managedIdentity, specimenWorkspace }: {
  draft: Draft; selected?: Specimen; update: DraftEditor; onTemplate: (section: Section) => void;
  acknowledgeDiagnosis?: () => void; readOnly: boolean; managedIdentity: boolean; specimenWorkspace: (findings: ReactNode) => ReactNode;
}) {
  const { can } = useAccess();
  function field(section: Section, withTemplate = false) {
    const specimenId = selected?.id ?? "";
    return <SectionField key={section} section={section} readOnly={readOnly} value={sectionText(draft, specimenId, section)}
      resizeContext={`${draft.reportId}:${section === "diagnosis" || section === "clinical_information" || section === "comments" ? "" : specimenId}`}
      change={value => update(previous => updateSection(previous, specimenId, section, value))}
      openTemplate={withTemplate && can("template.use") && (selected || sectionContributions(draft, specimenId, section).length)
        ? () => onTemplate(section) : undefined} />;
  }
  return <section className="report-editor" aria-label="Report editor">
    <div className="editor-body">
      <div className="editor-group">
        {field("diagnosis", true)}
        <div className="diagnosis-review">
          <p className="fine-print shared-diagnosis-label" hidden={draft.diagnosisReviewRequired}>Shared across the report</p>
          <p role="status" className="fine-print" aria-hidden={!draft.diagnosisReviewRequired}>
            Specimen information has changed. Review the shared diagnosis to ensure it remains accurate.
          </p>
          <button type="button" className="button secondary compact"
            aria-hidden={!draft.diagnosisReviewRequired} disabled={readOnly || !draft.diagnosisReviewRequired}
            onClick={acknowledgeDiagnosis ?? (() => update(previous => ({ ...previous, diagnosisReviewRequired: false })))}>Acknowledge Diagnosis review</button>
        </div>
        {field("clinical_information", true)}
      </div>
      {specimenWorkspace(selected && <section className="editor-group"><h3 className="report-group-title">Specimen findings</h3>
        {field("gross_description", true)}
        {field("microscopic_description", true)}
        {optionalFindings.map(section => <OptionalFindingField key={section} specimen={selected} section={section}
          update={update} readOnly={readOnly} hasSavedForm={sectionContributions(draft, selected.id, section).length > 0}
          openTemplate={section === "immunohistochemistry" && can("template.use") ? () => onTemplate(section) : undefined} />)}
      </section>)}
      <section className="editor-group"><h3 className="report-group-title">Report details</h3>{field("comments")}
        <Field label="Reporting pathologist"><input value={draft.pathologist} readOnly={readOnly || managedIdentity}
          onChange={event => update(previous => ({ ...previous, pathologist: event.target.value }))} /></Field>
      </section>
    </div>
  </section>;
}

export function App({ initialDraft = null }: { initialDraft?: Draft | null } = {}) {
  const access = useAccess();
  return <NotificationProvider scope={access.available ? access.id ?? "temporary" : null}><Workspace initialDraft={initialDraft} /></NotificationProvider>;
}

function Workspace({ initialDraft }: { initialDraft: Draft | null }) {
  const access = useAccess();
  const notifySuccess = useSuccessNotification();
  const canReadReports = access.can("report.read");
  const registryAccess = access.registry;
  const canSeeRecent = canReadReports && access.can("patient.read") && access.can("case.read");
  const [preparedCase, setPreparedCase] = useState<PersistentCase>();
  const [preparedCaseAcknowledgment, setPreparedCaseAcknowledgment] = useState<string>();
  const [specimenForCase, setSpecimenForCase] = useState(false);
  const [assignmentCase, setAssignmentCase] = useState<PersistentCase>();
  const [storage, setStorage] = useState<StorageMode>(initialDraft ? "temporary" : "checking");
  const [canonicalCase, setCanonicalCase] = useState<PersistentCase>();
  const [lease, setLease] = useState<Lease>();
  const [needsReload, setNeedsReload] = useState(false);
  const [templateStates, setTemplateStates] = useState<PersistentDraft["templates"]>({});
  const [savedPreview, setSavedPreview] = useState<Draft>();
  const [uncertainCase, setUncertainCase] = useState(false);
  const [reviewedCases, setReviewedCases] = useState<ReportSummary[]>();
  const [caseOffset, setCaseOffset] = useState(0);
  const [moreCases, setMoreCases] = useState(false);
  const [formRecovery, setFormRecovery] = useState<"conflict" | "uncertain" | "committed">();
  const [reviewedReport, setReviewedReport] = useState<{ info: PersistentCase; record: PersistentDraft }>();
  const caseFormBase = useRef<PersistentCase | undefined>(undefined);
  const specimenFormBase = useRef<Specimen | undefined>(undefined);
  const leaseRef = useRef<{ id: string; lease: Lease } | undefined>(undefined);
  const savedDraftRef = useRef<Draft | undefined>(undefined);
  const releasePending = useRef<Promise<void>>(Promise.resolve());
  const persistent = storage === "persistent";
  const [draft, setDraft] = useState<Draft | null>(initialDraft);
  const [initialDestination] = useState<Destination>(() => initialDraft
    ? { page: "report", id: initialDraft.reportId } : destination());
  const { route, commit } = useNavigation(initialDestination, (next, delta) => void navigate(next, delta));
  const view = route.page;
  const [recent, setRecent] = useState<RecentAccess[]>([]);
  const recentWrites = useRef(Promise.resolve());
  const recentGeneration = useRef(0);
  const [visitedSearch, setVisitedSearch] = useState(view === "search");
  const [decision, setDecision] = useState<Decision>();
  const decisionResolver = useRef<((value?: string) => void) | null>(null);
  const patientFormGuard = useRef<(() => Promise<boolean>) | null>(null);
  const navigationPending = useRef(false);
  const initialLoaded = useRef(false);
  const scrollPositions = useRef(new Map<string, number>());
  const specimenPositions = useRef(new Map<string, string>());
  const [patient, setPatient] = useState<PatientRecord>();
  const [registrationSuggestion, setRegistrationSuggestion] = useState<RegistrationSuggestion>();
  const [reports, setReports] = useState<ReportSummary[]>([]);
  const [revision, setRevision] = useState<number>();
  const [savedNotice, setSavedNotice] = useState(false);
  const [selectedId, setSelectedId] = useState(initialDraft?.specimens[0]?.id ?? "");
  const [dirty, setDirty] = useState(false);
  const [modal, setModal] = useState<EditorModal>(null);
  const [target, setTarget] = useState<{ specimenId: string; section: Section } | null>(null);
  const [busy, setBusy] = useState(false);
  const [savingManually, setSavingManually] = useState(false);
  const [manualSaveAcknowledgment, setManualSaveAcknowledgment] = useState<{ reportId: string; epoch: number }>();
  const shortcutScope = useRef<HTMLElement>(null);
  const reportGrid = useRef<HTMLDivElement>(null);
  const writingScroll = useRef<HTMLDivElement>(null);
  const reportHeaderScope = useRef<HTMLDivElement>(null);
  const editorContext = useReportContext(view === "report" && !!draft, shortcutScope, reportGrid, writingScroll);
  const [error, setError] = useState("");
  const [catalog, setCatalog] = useState<SpecimenName[]>([]);
  const activeRequest = useRef(false);
  const backgroundSave = useRef(false);
  const editEpoch = useRef(0);
  const firstUnsavedAt = useRef<number | undefined>(undefined);
  const deferredNavigation = useRef<Parameters<typeof navigate> | undefined>(undefined);
  const unconfirmedSave = useRef<{ id: string; revision: number; saveId: string; epoch: number } | undefined>(undefined);
  const [saveFailure, setSaveFailure] = useState<{ reason?: string }>();
  const saveFailed = saveFailure !== undefined;
  const [reportAccess, setReportAccess] = useState<ReportAccess>();
  const [finalization, setFinalization] = useState<{ reportId: string; revision: number; leaseId: string }>();
  const [finalizationError, setFinalizationError] = useState<unknown>();
  const [revisionMetadata, setRevisionMetadata] = useState<RevisionMetadata | null>(null);
  const [startingRevision, setStartingRevision] = useState<RevisionKind>();
  const [previewVersion, setPreviewVersion] = useState<string>();
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyPreview, setHistoryPreview] = useState<{ id: string; draft: Draft }>();
  const canReadHistory = access.managed && access.can("audit.clinical") && access.can("patient.read") && access.can("report.read");
  const [issuedVersions, setIssuedVersions] = useState<{ id: string; version_number: number }[]>([]);
  const [priorAddenda, setPriorAddenda] = useState<AuthorizedReportDocument["addenda"]>();
  const [priorAddendaReviewed, setPriorAddendaReviewed] = useState(false);
  const [followup, setFollowup] = useState<RevisionFollowup[]>([]);
  const [showFollowup, setShowFollowup] = useState(false);
  const [followupTarget, setFollowupTarget] = useState<string>();
  const [followupMode, setFollowupMode] = useState<FollowupMode>("history");
  const [notificationPrompt, setNotificationPrompt] = useState<AuthorizedReportDocument>();
  const [resumeConcern, setResumeConcern] = useState<RevisionFollowup>();
  const [removeFinding, setRemoveFinding] = useState<number>();
  const [removalReason, setRemovalReason] = useState("");
  const [discardRevision, setDiscardRevision] = useState(false);
  const [canonicalReview, setCanonicalReview] = useState<CanonicalRevisionReview>();
  const [choseReadOnly, setChoseReadOnly] = useState(false);
  const collaborativeChoices = useRef(new Map<string, string>());
  const [specimenFocus, setSpecimenFocus] = useState<SpecimenFocus>();
  const [specimenAction, setSpecimenAction] = useState<{ id: string; action: SpecimenAction } | null>(null);
  const [removal, setRemoval] = useState<{ draft: Draft; selectedId: string; dirty: boolean } | null>(null);
  const cancelSpecimenAction = useRef<HTMLButtonElement>(null);
  const selected = draft?.specimens.find(item => item.id === selectedId);
  useEffect(() => {
    if (specimenFocus && specimenFocus.id !== selected?.id) setSpecimenFocus(undefined);
    if (draft && selected) specimenPositions.current.set(draft.reportId, selected.id);
  }, [draft?.reportId, selected?.id]);
  const actionSpecimen = specimenAction && draft?.specimens.find(item => item.id === specimenAction.id);
  const targetSpecimen = target ? draft?.specimens.find(item => item.id === target.specimenId) : undefined;
  const registered = Boolean(selected && canonicalCase?.specimens.some(specimen => specimen.id === selected.id));
  const writable = access.available && (!persistent
    ? access.can("temporary.use")
    : Boolean(access.can("draft.edit") && reportAccess?.can_edit !== false && lease && !needsReload));

  useEffect(() => {
    if (specimenAction && (!writable || revisionMetadata || actionSpecimen?.id !== selectedId)) {
      setSpecimenAction(null);
    }
  }, [specimenAction, writable, revisionMetadata, actionSpecimen, selectedId]);

  useEffect(() => {
    if (storage !== "checking") return;
    const controller = new AbortController();
    storageMode(controller.signal).then(mode => { if (!controller.signal.aborted) setStorage(mode); }).catch(() => {});
    return () => controller.abort();
  }, [storage]);

  function rememberLease(id: string, value: Lease) {
    leaseRef.current = { id, lease: value };
    setLease(value);
  }

  function letGo() {
    const current = leaseRef.current;
    leaseRef.current = undefined;
    setLease(undefined);
    if (current) releasePending.current = releaseLease(current.id, current.lease).catch(() => {});
  }

  useEffect(() => {
    const id = draft?.reportId;
    if (!persistent || !id || !lease || !access.available || !access.can("draft.edit") || !canReadReports) return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const renewed = await renewLease(id, lease);
        if (active && leaseRef.current?.lease.lease_id === lease.lease_id) rememberLease(id, renewed);
      } catch (cause) {
        if (active && leaseRef.current?.lease.lease_id === lease.lease_id) {
          if (cause instanceof ApiError && cause.status === 403) {
            letGo();
            setReportAccess(current => current ? { ...current, can_edit: false } : current);
          } else if (uncertainWrite(cause) || (cause instanceof ApiError && cause.status === 401)) {
            setLease(undefined);
          } else {
            letGo();
          }
          setError(errorMessage(cause));
        }
      }
    }, Math.max(1000, Math.min(120000, new Date(lease.expires_at).getTime() - Date.now() - 30000)));
    return () => { active = false; window.clearTimeout(timer); };
  }, [draft?.reportId, lease, persistent, access.available, access.can("draft.edit"), canReadReports]);

  useEffect(() => {
    function releaseOnExit() {
      const current = leaseRef.current;
      if (current) void releaseLease(current.id, current.lease).catch(() => {});
    }
    window.addEventListener("pagehide", releaseOnExit);
    return () => window.removeEventListener("pagehide", releaseOnExit);
  }, []);


  useEffect(() => {
    const controller = new AbortController();
    api<SpecimenName[]>("/specimen-names", { signal: controller.signal }).then(items => {
      if (!controller.signal.aborted) setCatalog(items);
    }).catch(() => { /* Manual specimen entry remains available. */ });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function close() {
    if (activeRequest.current) return;
    if ((modal === "new" && uncertainCase) || formRecovery === "uncertain" || formRecovery === "committed") {
      setError("Review the current registered records before leaving this form.");
      return;
    }
    setModal(null);
    setFormRecovery(undefined);
    setReviewedReport(undefined);
    setError("");
  }

  function returnToEditor(cause?: unknown) {
    close();
    if (!(cause instanceof ApiError) || cause.status !== 422 || !draft) return;
    const detail = cause.detail as { code?: string; specimen_id?: string; issues?: { path?: unknown[] }[] };
    const specimens = draft.specimens;
    let item: Specimen | undefined;
    let field = "specimen_name";
    if (detail?.code === "finalization_registered_specimens_required") {
      field = "registration";
      item = specimens.find(s => !canonicalCase?.specimens.some(record => record.id === s.id));
    } else if (detail?.code === "finalization_specimen_name_required") {
      item = specimens.find(s => s.id === detail.specimen_id);
    } else {
      const paths = Array.isArray(detail) ? detail.map(issue => issue.loc) :
        Array.isArray(detail?.issues) ? detail.issues.map(issue => issue.path) : [];
      for (const path of paths) {
        if (!Array.isArray(path)) continue;
        const index = path.indexOf("specimens");
        const key = path[index + 1];
        const name = path[index + 2];
        if (index < 0 || !["identifier", "collection_date", "specimen_name", "fixative_preservation"].includes(name)) continue;
        item = typeof key === "number" ? specimens[key] : specimens.find(s => s.id === key);
        if (item) { field = name; break; }
      }
    }
    if (item) {
      setSelectedId(item.id);
      setSpecimenFocus({ id: item.id, field });
    }
  }

  function decide(options: Decision): Promise<string | undefined> {
    if (decisionResolver.current) return Promise.resolve(undefined);
    return new Promise(resolve => {
      decisionResolver.current = resolve;
      setDecision(options);
    });
  }

  function chooseDecision(value?: string) {
    const resolve = decisionResolver.current;
    decisionResolver.current = null;
    setDecision(undefined);
    resolve?.(value);
  }

  function workspaceScroller() {
    return (editorContext.wide ? writingScroll.current : reportGrid.current) ?? shortcutScope.current?.parentElement;
  }

  function showDestination(next: Destination, delta?: number) {
    scrollPositions.current.set(destinationUrl(route), workspaceScroller()?.scrollTop ?? 0);
    if (next.page === "search") setVisitedSearch(true);
    commit(next, delta);
  }

  useEffect(() => {
    workspaceScroller()?.scrollTo(0, scrollPositions.current.get(destinationUrl(route)) ?? 0);
  }, [route]);

  useEffect(() => {
    if (initialLoaded.current || (storage !== "persistent" && storage !== "temporary")) return;
    initialLoaded.current = true;
    if (initialDraft) { showDestination(initialDestination); return; }
    if (initialDestination.page === "patient" || initialDestination.page === "report") {
      void navigate(initialDestination, undefined, true);
    }
  }, [storage]);

  async function allowReplacement(allowSave = true) {
    if (!dirty) return true;
    const result = await decide({ title: "Unsaved report changes",
      message: "Choose what to do with the current working copy. Discarding these changes preserves the last saved draft.",
      actions: [
        ...(allowSave && revision !== undefined && writable ? [{ label: "Save draft and continue", value: "save" }] : []),
        { label: "Discard unsaved changes and continue", value: "discard", destructive: true },
      ],
    });
    if (result === "save") { await saveWorkingCopy(); return true; }
    return result === "discard";
  }

  function openDraft(record: StoredReport, navigateToEditor = true) {
    const next = restoreDraft(record.draft);
    savedDraftRef.current = next;
    setRemoval(null);
    setDraft(next);
    setSelectedId(next.specimens.find(item => item.id === specimenPositions.current.get(next.reportId))?.id ??
      next.specimens[0]?.id ?? "");
    setRevision(record.revision);
    setDirty(false);
    setSaveFailure(undefined);
    setSavedNotice(false);
    markOpened(next.reportId);
    if (navigateToEditor) showDestination({ page: "report", id: next.reportId });
    setModal(null);
  }

  async function reviewSavedDraft() {
    if (!draft) return;
    const stored = await readDraft(draft.reportId);
    if (!stored) throw new Error("There is no saved working draft to review.");
    setSavedPreview(restoreDraft(stored.draft));
    setModal("savedPreview");
  }

  function displayAuthorized(document: AuthorizedReportDocument) {
    const frozen = restoreDraft(document.draft);
    savedDraftRef.current = frozen;
    setDraft(frozen);
    setSelectedId(id => frozen.specimens.find(item => item.id === id)?.id ?? frozen.specimens[0]?.id ?? "");
    setRemoval(null);
    setRevision(undefined);
    setRevisionMetadata(null);
    setTemplateStates({});
    setDirty(false);
    setNeedsReload(false);
    firstUnsavedAt.current = undefined;
    unconfirmedSave.current = undefined;
    setSaveFailure(undefined);
    setSavedNotice(false);
    setModal(null);
  }

  function applyPersistentDraft(record: PersistentDraft, keepSelection = true) {
    setRevisionMetadata(record.revision_metadata ?? null);
    applyReportStatus(record);
    const next = restoreDraft(record.draft);
    savedDraftRef.current = next;
    setDraft(next);
    setSelectedId(id => next.specimens.find(item => item.id ===
      (keepSelection ? id : specimenPositions.current.get(next.reportId)))?.id ?? next.specimens[0]?.id ?? "");
    setRevision(record.revision);
    setTemplateStates(record.templates);
    setRemoval(null);
    setDirty(false);
    setNeedsReload(false);
    firstUnsavedAt.current = undefined;
    unconfirmedSave.current = undefined;
    setSaveFailure(undefined);
  }

  function applyReportStatus(record: PersistentDraft) {
    if (record.report_status) setReportAccess(current => current ? { ...current, status: record.report_status } : current);
  }

  async function resumeLease(id: string) {
    const held = leaseRef.current?.id === id ? leaseRef.current.lease : undefined;
    if (held && lease && Date.parse(lease.expires_at) > Date.now()) return held;
    if (held) {
      try { return await renewLease(id, held); }
      catch (cause) {
        if (!(cause instanceof ApiError) || (cause.detail as { code?: string })?.code !== "invalid_or_expired_lease")
          throw cause;
        leaseRef.current = undefined;
      }
    }
    await releasePending.current;
    return acquireLease(id);
  }

  async function collaborativeEditing(id: string, info: PersistentCase, eligibility: ReportAccess, requestEdit: boolean) {
    const assigned = info.assigned_pathologist_id === undefined ? eligibility.assigned_pathologist_id : info.assigned_pathologist_id;
    if (!assigned || assigned === access.id || leaseRef.current?.id === id) return true;
    const key = `pathodesk.collaboration.${access.id}.${id}.${assigned}`;
    let previous = collaborativeChoices.current.get(key);
    try { previous ??= sessionStorage.getItem(key) ?? undefined; } catch { /* The tab still keeps an in-memory choice. */ }
    if (previous === "edit" || (previous === "read" && !requestEdit)) return previous === "edit";
    const name = info.assigned_pathologist_name ?? eligibility.assigned_pathologist_name ?? "another pathologist";
    const answer = await decide({ title: "Case assigned to another pathologist",
      message: `This case is assigned to ${name}. You can edit this report without changing its assignment. Your changes will be recorded in the report history.`,
      actions: [{ label: "Open read-only", value: "read" }, { label: "Edit report", value: "edit" }],
    });
    const choice = answer === "edit" ? "edit" : "read";
    collaborativeChoices.current.set(key, choice);
    try { sessionStorage.setItem(key, choice); } catch { /* In-memory choice remains available. */ }
    return choice === "edit";
  }

  async function loadPersistentReport(id: string, caseId: string, navigateToEditor = true, knownAccess?: ReportAccess,
                                      requestEdit = false) {
    const info = await api<PersistentCase>(persistentPath(`/cases/${caseId}`));
    const eligibility = knownAccess ?? await api<ReportAccess>(reportPath(id));
    setPreviewVersion(undefined);
    setHistoryOpen(false);
    setHistoryPreview(undefined);
    setPriorAddenda(undefined);
    setRevisionMetadata(null);
    setFollowup([]);
    setIssuedVersions([]);
    if (eligibility.has_authorized_snapshot) {
      if (!canReadHistory) {
        const versions = await api<{ id: string; version_number: number }[]>(`${reportPath(id)}/issued-versions`);
        setIssuedVersions(versions);
      }
      if (access.can("report.authorize")) setFollowup(await api<RevisionFollowup[]>(`${reportPath(id)}/revision-followup`));
    }
    if (eligibility.has_authorized_snapshot && (!eligibility.working_revision_active || !eligibility.can_edit)) {
      const document = await api<AuthorizedReportDocument>(`${reportPath(id)}/finalized`);
      letGo();
      setCanonicalCase(info);
      setReportAccess(eligibility);
      setChoseReadOnly(false);
      displayAuthorized(document);
      markOpened(id);
      if (navigateToEditor) showDestination({ page: "report", id });
      return;
    }
    let record = await readDraft(id);
    if (eligibility.working_revision_active && eligibility.current_issued_version_id) {
      const original = await revisionDocuments(id, eligibility.current_issued_version_id);
      setPriorAddenda([...(original.carried_findings ?? []), ...(original.addenda ?? [])]);
    }
    let token: Lease | undefined;
    const mayEdit = access.can("draft.edit") && eligibility.can_edit !== false;
    const shouldEdit = mayEdit && await collaborativeEditing(id, info, eligibility, requestEdit);
    setChoseReadOnly(mayEdit && !shouldEdit);
    if (shouldEdit) {
      try { token = await resumeLease(id); }
      catch (cause) {
        if (!(cause instanceof ApiError && [403, 409].includes(cause.status))) throw cause;
        setError(errorMessage(cause));
      }
    }
    try {
      if (token) record = await readDraft(id) ?? await post<PersistentDraft>(`${reportPath(id)}/draft`, { lease_id: token.lease_id });
      if (!token || leaseRef.current?.id !== id) letGo();
      if (token) rememberLease(id, token);
      setReportAccess(eligibility);
      setCanonicalCase(info);
      if (record) {
        applyPersistentDraft(record, false);
      } else {
        setDraft(null);
        setRevision(undefined);
        setDirty(false);
        setNeedsReload(false);
        setTemplateStates({});
      }
      setUncertainCase(false);
      setReviewedCases(undefined);
      setSavedNotice(false);
      setModal(null);
      markOpened(id);
      if (navigateToEditor) showDestination({ page: "report", id });
    } catch (cause) {
      if (token && leaseRef.current?.lease.lease_id === token.lease_id) letGo();
      else if (token) void releaseLease(id, token).catch(() => {});
      throw cause;
    }
  }

  async function refreshEditing(reload: boolean, requestEdit = false) {
    if (!draft || (reload && !await allowReplacement(false))) return;
    const id = draft.reportId;
    if (reload || !dirty) {
      await loadPersistentReport(id, draft.caseId, reload, undefined, requestEdit);
      return;
    }
    const eligibility = await api<ReportAccess>(reportPath(id));
    setReportAccess(eligibility);
    if (eligibility.can_edit === false) {
      letGo();
      return;
    }
    const held = leaseRef.current?.id === id ? leaseRef.current.lease : undefined;
    const token = await resumeLease(id);
    try {
      const [record, info] = await Promise.all([
        readDraft(id), api<PersistentCase>(persistentPath(`/cases/${draft.caseId}`)),
      ]);
      const pending = unconfirmedSave.current;
      if (record && pending?.id === id && record.revision === pending.revision + 1 &&
          record.last_save_id === pending.saveId) {
        applyReportStatus(record);
        savedDraftRef.current = restoreDraft(record.draft);
        setRevision(record.revision);
        setTemplateStates(record.templates);
        unconfirmedSave.current = undefined;
      }
      const baseline = savedDraftRef.current;
      const recovered = record && pending?.id === id && record.last_save_id === pending.saveId &&
        record.revision === pending.revision + 1;
      if (!record || (!recovered && record.revision !== revision) || !baseline ||
        JSON.stringify(serializeDraft(baseline)) !== JSON.stringify(serializeDraft(restoreDraft(record.draft))) ||
        info.modified_at !== canonicalCase?.modified_at) {
        setNeedsReload(true);
        throw new Error("The saved draft has changed. Your unsaved text is still available for review.");
      }
      rememberLease(id, token);
      if (recovered && editEpoch.current === pending?.epoch) {
        applyPersistentDraft(record);
        setSavedNotice(true);
      }
      setNeedsReload(false);
      setSaveFailure(undefined);
    } catch (cause) {
      if (held?.lease_id !== token.lease_id) void releaseLease(id, token).catch(() => {});
      throw cause;
    }
  }

  async function perform(action: () => Promise<void>) {
    if (activeRequest.current) return;
    activeRequest.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (error) {
      if (persistent && error instanceof ApiError) {
        const detail = error.detail as { code?: string } | undefined;
        if (detail?.code === "invalid_or_expired_lease") letGo();
        if (detail?.code === "report_not_assigned" || detail?.code === "report_not_editable") {
          letGo();
          setReportAccess(current => current ? { ...current, can_edit: false } : current);
        }
        if (["stale_draft_revision", "stale_case_metadata", "canonical_case_changed", "canonical_patient_changed",
          "canonical_specimen_changed"].includes(detail?.code ?? "")) setNeedsReload(true);
      }
      setError(errorMessage(error));
    } finally {
      activeRequest.current = false;
      setBusy(false);
    }
  }

  async function reviewFormState() {
    if (!draft) return;
    const [info, record] = await Promise.all([
      api<PersistentCase>(persistentPath(`/cases/${draft.caseId}`)), readDraft(draft.reportId),
    ]);
    if (!record) throw new Error("The working draft is no longer available. Your pending input is still here.");
    setReviewedReport({ info, record });
  }

  async function acceptFormState() {
    if (!draft || !reviewedReport) return;
    const previous = reviewedReport;
    const baseline = savedDraftRef.current;
    const keepWorkingCopy = Boolean(dirty && baseline && previous.record.revision === revision &&
      JSON.stringify(serializeDraft(baseline)) === JSON.stringify(serializeDraft(restoreDraft(previous.record.draft))));
    if (dirty && !keepWorkingCopy && !await allowReplacement(false)) return;
    await releasePending.current;
    const token = leaseRef.current?.lease ?? await acquireLease(draft.reportId);
    try {
      const [record, info] = await Promise.all([
        readDraft(draft.reportId), api<PersistentCase>(persistentPath(`/cases/${draft.caseId}`)),
      ]);
      if (!record || JSON.stringify(record.draft) !== JSON.stringify(previous.record.draft) ||
        record.revision !== previous.record.revision || info.modified_at !== previous.info.modified_at) {
        setReviewedReport(undefined);
        throw new Error("The server record changed again. Retrieve and review it before continuing.");
      }
      rememberLease(draft.reportId, token);
      setCanonicalCase(info);
      if (keepWorkingCopy) setNeedsReload(false);
      else applyPersistentDraft(record);
      const promotionConfirmed = modal === "registerSpecimen" && info.specimens.some(item => item.id === selectedId);
      if (formRecovery === "committed" || promotionConfirmed) {
        setModal(null);
        if (promotionConfirmed) setSavedNotice(true);
      }
      setFormRecovery(undefined);
      setReviewedReport(undefined);
    } catch (cause) {
      if (!leaseRef.current) await releaseLease(draft.reportId, token).catch(() => {});
      throw cause;
    }
  }

  const recoveryPanel = formRecovery || !writable ? <section className="form-stack" aria-label="Review current case and draft">
    <button type="button" className="button secondary" disabled={busy} onClick={() => void perform(reviewFormState)}>
      Retrieve current case and draft
    </button>
    {reviewedReport && <>
      <p>Current case {reviewedReport.info.accession_number}. Received {reviewedReport.info.date_received}.
        {reviewedReport.info.requesting_service && ` Service: ${reviewedReport.info.requesting_service}.`}
        {reviewedReport.info.requesting_physician && ` Physician: ${reviewedReport.info.requesting_physician}.`}</p>
      <ul>{reviewedReport.record.draft.case.specimens.map(item => <li key={item.id}>
        {item.identifier} · {item.specimen_name} {item.collection_date} {item.fixative_preservation}
      </li>)}</ul>
      <p>{dirty ? "Unsaved report text remains in the editor. Applying the reviewed draft requires separate confirmation."
        : "Review the current details before continuing. Pending form input stays available."}</p>
      <button type="button" className="button secondary" disabled={busy} onClick={() => void perform(acceptFormState)}>
        {formRecovery === "committed" ? "Open the confirmed result" : "I reviewed the current details"}
      </button>
    </>}
  </section> : undefined;

  function create(data: object) {
    if (activeRequest.current) return;
    void perform(async () => {
      if (!await allowReplacement()) return;
      if (!persistent) { openDraft(await post<StoredReport>("/reports/drafts", data)); return; }
      if (!patient) return;
      let registeredCase: PersistentCase;
      try {
        registeredCase = await post<PersistentCase>(persistentPath(`/patients/${patient.id}/cases`), data);
      } catch (cause) {
        if (!uncertainWrite(cause)) throw cause;
        setUncertainCase(true);
        setReviewedCases(undefined);
        throw new Error("Case registration may already have succeeded. Review the current cases before trying again.");
      }
      try {
        setReports(await patientCases(patient.id));
        if (!canReadReports) {
          setModal(null);
          setPreparedCase(registeredCase);
          setPreparedCaseAcknowledgment(registeredCase.id);
          return;
        }
        await loadPersistentReport(registeredCase.report_id, registeredCase.id);
        notifySuccess({ id: `case:${registeredCase.id}`, title: "Case created successfully." });
      } catch {
        setUncertainCase(true);
        setReviewedCases(undefined);
        throw new Error(`Case ${registeredCase.accession_number} was registered. Review the current cases to open its report.`);
      }
    });
  }

  function openExample() {
    void perform(async () => {
      if (await allowReplacement()) openDraft(await post<StoredReport>("/reports/example", {}));
    });
  }

  async function loadPatient(id: string, confirmedMessage?: string, explicit = false) {
      const [record, linkedReports] = await Promise.all([
        persistent ? persistentPatient(id, explicit) : api<PatientRecord>(`/patients/${id}`),
        persistent ? patientCases(id) : api<ReportSummary[]>(`/patients/${id}/reports`),
      ]).catch(cause => {
        if (confirmedMessage) throw new Error(`${confirmedMessage} Search for the patient again to retrieve the record.`);
        throw cause;
      });
      function refresh(current: Draft): Draft {
        return current.patientId !== record.id ? current : {
          ...current, givenNames: [record.first_name, record.middle_names].filter(part => part?.trim()).join(" "),
          familyName: record.last_name, birthDate: record.birth_date, sex: record.administrative_gender,
          identifiers: [{ system: laboratoryIdentifierSystem, value: record.laboratory_identifier }, ...record.external_identifiers],
        };
      }
      if (!persistent) {
        setDraft(current => current && refresh(current));
        setRemoval(current => current && { ...current, draft: refresh(current.draft) });
      }
      setPatient(record);
      setReports(linkedReports);
      setCaseOffset(linkedReports.length);
      setMoreCases(persistent && linkedReports.length === casePageSize);
  }

  function openPatient(id: string) { void navigate({ page: "patient", id }); }
  function openCasePreparation(id: string) {
    void perform(async () => {
      const match = reports.find(item => item.id === id);
      if (match?.case_id) setPreparedCase(await api<PersistentCase>(persistentPath(`/cases/${match.case_id}?intent=open`)));
    });
  }

  function openReport(id: string) {
    void navigate({ page: "report", id });
  }

  function finishPatientForm(id: string, confirmedMessage?: string) {
    setModal(null);
    void perform(async () => {
      await loadPatient(id, confirmedMessage);
      showDestination({ page: "patient", id });
      if (view === "reports") setModal("new");
    });
  }

  useEffect(() => {
    if (!persistent || !access.managed || !access.available || !canSeeRecent || view !== "home") return;
    const controller = new AbortController();
    const generation = recentGeneration.current;
    recentWrites.current.then(() => api<RecentAccess[]>("/workspace/recent", { signal: controller.signal })).then(
      items => { if (!controller.signal.aborted && generation === recentGeneration.current) setRecent(items); },
      cause => {
        if (controller.signal.aborted) return;
        if (cause instanceof ApiError && cause.status === 403) setRecent([]);
        setError(errorMessage(cause));
      },
    );
    return () => controller.abort();
  }, [persistent, access.id, access.managed, access.available, canSeeRecent, view]);

  async function clearRecent() {
    recentGeneration.current += 1;
    try {
      const clear = recentWrites.current.then(() => {
        if (isBrowserUser(access.id)) return api<void>("/workspace/recent", { method: "DELETE" });
      });
      recentWrites.current = clear.catch(() => {});
      await clear;
      setRecent([]);
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  function markOpened(id: string) {
    if (persistent && access.managed) {
      recentWrites.current = recentWrites.current.then(() => {
        if (isBrowserUser(access.id)) return api<void>(`/workspace/recent/${id}`, { method: "PUT" });
      })
        .catch(cause => setError(errorMessage(cause)));
      return;
    }
    const openedAt = Date.now();
    setRecent(previous => [{ id, openedAt }, ...previous.filter(item => item.id !== id)].slice(0, 20));
  }

  async function navigate(next: Destination, delta?: number, direct = false, startReport = false) {
    if ((next.page === "report" && !canReadReports) ||
      ((next.page === "patient" || next.page === "search") && !access.can("patient.read"))) return;
    if (backgroundSave.current || storage === "checking") {
      deferredNavigation.current = [next, delta, direct, startReport];
      return;
    }
    if (navigationPending.current || decisionResolver.current || activeRequest.current ||
      (storage !== "persistent" && storage !== "temporary")) return;
    if (!delta && !direct && destinationUrl(next) === destinationUrl(route) && next.page === route.page && !modal) return;
    navigationPending.current = true;
    try {
      if (patientFormGuard.current && !await patientFormGuard.current()) return;
      if ((modal === "new" && uncertainCase) || formRecovery === "uncertain" || formRecovery === "committed") {
        setError("Review the current registered records before leaving this form.");
        return;
      }
      await perform(async () => {
        const explicit = !direct || (performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined)?.type !== "reload";
        let releaseAfterNavigation = !dirty;
        if (delta && view === "report" && dirty && next.page !== "report") {
          const choice = await decide({ title: "Unsaved report changes",
            message: "Choose how to leave this report. Your saved draft remains available.",
            actions: [
              { label: "Keep working copy and continue", value: "keep" },
              ...(writable && revision !== undefined ? [{ label: "Save draft and continue", value: "save" }] : []),
              { label: "Discard unsaved changes and continue", value: "discard", destructive: true },
            ],
          });
          if (!choice) return;
          if (choice === "save") { await saveWorkingCopy(); releaseAfterNavigation = true; }
          if (choice === "discard") {
            setDraft(savedDraftRef.current ?? null);
            setSelectedId(savedDraftRef.current?.specimens.find(item => item.id === selectedId)?.id ??
              savedDraftRef.current?.specimens[0]?.id ?? "");
            setDirty(false);
            setRemoval(null);
            releaseAfterNavigation = true;
          }
        }
        let flushed = false;
        if (!delta && view === "report" && dirty && persistent && writable && revision !== undefined &&
            (next.page !== "report" || next.id !== draft?.reportId)) {
          await saveWorkingCopy();
          flushed = true;
          releaseAfterNavigation = true;
        }
        if (next.page === "report") {
          if (draft?.reportId === next.id) {
            if (persistent && (!dirty || !needsReload)) {
              try { await refreshEditing(false); }
              catch (cause) {
                if (!dirty) setNeedsReload(true);
                setError(errorMessage(cause));
              }
            }
            if (!persistent || dirty) markOpened(next.id);
          } else {
            if (!flushed && !await allowReplacement()) return;
            if (persistent) {
              const metadata = await api<ReportAccess>(reportPath(next.id) + (explicit ? "?intent=open" : ""));
              await loadPersistentReport(next.id, metadata.case_id, false, metadata);
            } else openDraft(await api<StoredReport>(`/reports/drafts/${next.id}`), false);
          }
        } else if (next.page === "patient") {
          await loadPatient(next.id, undefined, explicit);
        }
        if (next.page !== "report" && persistent && releaseAfterNavigation) letGo();
        setModal(startReport && next.page === "patient" ? "new" : null);
        setTarget(null);
        setSpecimenAction(null);
        showDestination(next, delta);
      });
    } finally {
      navigationPending.current = false;
    }
  }

  const saveAvailable = view === "report" && Boolean(draft) && revision !== undefined && canReadReports &&
    writable && dirty && !busy && !modal && !target && !decision && !historyOpen && !historyPreview;
  const canSaveNow = () => saveAvailable && !activeRequest.current && !backgroundSave.current &&
    !navigationPending.current && !decisionResolver.current && !document.querySelector("dialog:modal");
  useShortcut(shortcuts.saveDraft, shortcutScope, canSaveNow, save,
    view === "report" && canReadReports && Boolean(draft), reportHeaderScope);
  const showManualSaveAcknowledgment = Boolean(savedNotice && !dirty && draft && manualSaveAcknowledgment &&
    manualSaveAcknowledgment.reportId === draft.reportId && manualSaveAcknowledgment.epoch === editEpoch.current);
  useEffect(() => {
    if (!manualSaveAcknowledgment) return;
    const timer = window.setTimeout(() => setManualSaveAcknowledgment(undefined), 1800);
    return () => window.clearTimeout(timer);
  }, [manualSaveAcknowledgment]);

  function acknowledgeSaveFailure(cause: unknown) {
    const message = errorMessage(cause);
    const reason = message.startsWith("Could not reach the local PathoDesk API.")
      ? "Could not reach the local PathoDesk API."
      : message.startsWith("Save cancelled.") ? "Save was cancelled." : undefined;
    setSaveFailure({ reason });
  }

  function save() {
    if (!draft || !canSaveNow()) return;
    const submitted = { reportId: draft.reportId, epoch: editEpoch.current };
    setManualSaveAcknowledgment(undefined);
    setSavingManually(true);
    void perform(async () => {
      try {
        if (await saveWorkingCopy()) setManualSaveAcknowledgment(submitted);
      }
      catch (cause) {
        acknowledgeSaveFailure(cause);
        throw cause;
      } finally {
        setSavingManually(false);
      }
    });
  }

  async function saveWorkingCopy() {
    if (!draft || revision === undefined) return;
      const submittedEpoch = editEpoch.current;
      if (persistent) {
      if (savedDraftRef.current && JSON.stringify(serializeDraft(savedDraftRef.current)) === JSON.stringify(serializeDraft(draft))) {
        setDirty(false);
        firstUnsavedAt.current = undefined;
        setSaveFailure(undefined);
        return;
      }
      const record = await savePersistent(draft);
      if (editEpoch.current === submittedEpoch) {
        applyPersistentDraft(record);
        setSavedNotice(true);
        return true;
      } else {
        savedDraftRef.current = restoreDraft(record.draft);
        setRevision(record.revision);
        setTemplateStates(record.templates);
        applyReportStatus(record);
        unconfirmedSave.current = undefined;
        firstUnsavedAt.current = Date.now();
        setSaveFailure(undefined);
      }
        return;
      }
      const stored = await put<StoredReport>(`/reports/drafts/${draft.reportId}`, { draft: serializeDraft(draft), revision });
      const canonical = restoreDraft(stored.draft);
      savedDraftRef.current = canonical;
      setRevision(stored.revision);
      setSaveFailure(undefined);
      if (editEpoch.current !== submittedEpoch) return;
      setDraft(current => current === draft ? canonical : current);
      setRemoval(current => current && { ...current, dirty: true });
      setDirty(false);
      setSavedNotice(true);
      return true;
  }

  async function savePersistent(current: Draft) {
    if (!lease || revision === undefined || needsReload) throw new Error("Restore editing access before saving.");
    const submittedEpoch = editEpoch.current;
    const body = { draft: serializeDraft(current), revision, lease_id: lease.lease_id, save_id: crypto.randomUUID() };
    const path = `${reportPath(current.reportId)}/draft`;
    async function send(command: typeof body & { confirm_provisional_identity_changes?: string[] }) {
      try { return await put<PersistentDraft>(path, command); }
      catch (cause) {
        if (uncertainWrite(cause)) {
          unconfirmedSave.current = { id: current.reportId, revision: body.revision, saveId: body.save_id, epoch: submittedEpoch };
          const observed = await readDraft(current.reportId).catch(() => undefined);
          if (observed?.last_save_id === body.save_id && observed.revision === body.revision + 1) return observed;
          setLease(undefined);
        }
        throw cause;
      }
    }
    try { return await send(body); }
    catch (cause) {
      if (!(cause instanceof ApiError) || (cause.detail as { code?: string })?.code !== "confirm_specimen_identity_change")
        throw cause;
      const changed = current.specimens.filter(item => {
        const previous = savedDraftRef.current?.specimens.find(specimen => specimen.id === item.id);
        return previous && specimenIdentityChanged(previous, item);
      });
      if (!changed.length || await decide({ title: "Review changed specimen context",
        message: "The saved specimen context has changed. Keep the existing findings for clinical review?",
        actions: [{ label: "Keep findings for review", value: "continue" }],
      }) !== "continue")
        throw new Error("Save cancelled. Your changes remain in the editor.");
      return send({ ...body, confirm_provisional_identity_changes: changed.map(item => item.id) });
    }
  }

  async function mutatePersistent(action: (access: { lease_id: string; revision: number }) => Promise<PersistentDraft>) {
    if (!draft || !lease || revision === undefined || needsReload) return;
    const saved = dirty ? await savePersistent(draft) : undefined;
    if (saved) applyPersistentDraft(saved);
    let next;
    try {
      next = await action({ lease_id: lease.lease_id, revision: saved?.revision ?? revision });
    } catch (cause) {
      if ((cause instanceof ApiError && cause.status >= 500) ||
        (cause instanceof Error && cause.message.startsWith("Could not reach"))) setNeedsReload(true);
      throw cause;
    }
    applyPersistentDraft(next);
    setSavedNotice(true);
    setModal(null);
    try {
      setCanonicalCase(await api<PersistentCase>(persistentPath(`/cases/${draft.caseId}`)));
    } catch {
      setLease(undefined);
      throw new Error("The change was saved. PathoDesk will refresh the case details.");
    }
  }

  async function readCommittedDraft(message: string) {
    try {
      const current = draft && await readDraft(draft.reportId);
      if (current) return current;
    } catch { /* The mutation already committed. */ }
    setFormRecovery("committed");
    throw new Error(message + " Retrieve the current case and draft before continuing.");
  }

  async function mutateForm(action: Parameters<typeof mutatePersistent>[0]) {
    if (!writable || busy || formRecovery) return;
    await perform(async () => {
      let actionReturned = false;
      let actionAttempted = false;
      try {
        await mutatePersistent(async access => {
          actionAttempted = true;
          const record = await action(access);
          actionReturned = true;
          return record;
        });
      } catch (cause) {
        const code = cause instanceof ApiError ? (cause.detail as { code?: string })?.code : undefined;
        if (actionReturned) throw new Error("The change was saved. Reopen the report to refresh its canonical metadata.");
        if (formRecovery === undefined && (uncertainWrite(cause) ||
          ["stale_draft_revision", "stale_case_metadata", "canonical_case_changed", "canonical_patient_changed",
            "canonical_specimen_changed", "invalid_or_expired_lease"].includes(code ?? ""))) {
          setFormRecovery(previous => previous ?? (actionAttempted && uncertainWrite(cause) ? "uncertain" : "conflict"));
          setReviewedReport(undefined);
          if (uncertainWrite(cause)) throw new Error(actionAttempted
            ? "The operation may already have succeeded. Review the current case and draft before trying again."
            : "The working draft save could not be confirmed. Review the saved draft before continuing with this form.");
        }
        throw cause;
      }
    });
  }

  function update(edit: (draft: Draft) => Draft) {
    if (!writable || (activeRequest.current && !backgroundSave.current && !savingManually)) return;
    editEpoch.current += 1;
    setRemoval(null);
    setDraft(previous => {
      if (!previous) return previous;
      const next = edit(previous);
      return { ...next, specimens: next.specimens.map(specimen =>
        specimen.findingsReviewRequired && !hasSpecimenFindings(next, specimen)
          ? { ...specimen, findingsReviewRequired: false } : specimen) };
    });
    setDirty(true);
    setSavedNotice(false);
  }

  useEffect(() => {
    if (!persistent || view !== "report" || !draft || !dirty || !writable || revision === undefined ||
        busy || modal || historyOpen || target || decision || specimenAction || saveFailed) return;
    firstUnsavedAt.current ??= Date.now();
    const delay = Math.min(1500, Math.max(0, firstUnsavedAt.current + 15_000 - Date.now()));
    const timer = window.setTimeout(() => {
      if (activeRequest.current || navigationPending.current || decisionResolver.current) return;
      backgroundSave.current = true;
      void perform(async () => {
        try { await saveWorkingCopy(); }
        catch (cause) {
          acknowledgeSaveFailure(cause);
          throw cause;
        } finally { backgroundSave.current = false; }
      });
    }, delay);
    return () => window.clearTimeout(timer);
  }, [persistent, view, draft, dirty, writable, revision, busy, modal, historyOpen, target, decision, specimenAction, saveFailed]);

  useEffect(() => {
    if (busy || (storage !== "persistent" && storage !== "temporary") || !deferredNavigation.current) return;
    const next = deferredNavigation.current;
    deferredNavigation.current = undefined;
    void navigate(...next);
  }, [busy, storage]);

  useEffect(() => {
    if (!persistent || !access.available || !canReadReports || !access.can("draft.edit") ||
        view !== "report" || !draft || lease || needsReload || (!dirty && !leaseRef.current) ||
        reportAccess?.can_edit === false) return;
    const reconnect = () => { if (!activeRequest.current) void perform(() => refreshEditing(false)); };
    const timer = window.setTimeout(reconnect, 750);
    const interval = window.setInterval(reconnect, 5000);
    window.addEventListener("online", reconnect);
    return () => { window.clearTimeout(timer); window.clearInterval(interval); window.removeEventListener("online", reconnect); };
  }, [persistent, access.available, canReadReports, access.can("draft.edit"), view, draft?.reportId, lease,
    needsReload, reportAccess?.can_edit, dirty]);

  function openNew() {
    if (storage === "checking" || storage === "unavailable") return;
    setError("");
    if (view === "patient" && patient) {
      setModal("new");
    }
    else if (view === "report" && draft) void navigate({ page: "patient", id: draft.patientId }, undefined, false, true);
    else void navigate({ page: "search" });
  }

  function focusSpecimen(id: string) {
    requestAnimationFrame(() => document.getElementById(id ? `select-specimen-${id}` : "add-specimen")?.focus());
  }

  function confirmSpecimenAction() {
    if (!draft || !specimenAction || !actionSpecimen || actionSpecimen.id !== selectedId || !writable || revisionMetadata || activeRequest.current) return;
    const { id, action } = specimenAction;
    if (persistent && canonicalCase?.specimens.some(item => item.id === id)) {
      setSpecimenAction(null);
      if (action === "remove") {
        setError("Registered specimens remain in the canonical case. Reset the draft findings if they need to be cleared.");
      } else void perform(() => mutatePersistent(access =>
        post<PersistentDraft>(`${reportPath(draft.reportId)}/draft/specimens/${id}/reset`, access)));
      return;
    }
    const next = changeDraftSpecimen(draft, id, action);
    if (action === "remove") {
      setRemoval({ draft, selectedId, dirty });
      const index = draft.specimens.findIndex(item => item.id === id);
      const nextId = selectedId === id ? next.specimens[Math.min(index, next.specimens.length - 1)]?.id ?? "" : selectedId;
      setSelectedId(nextId);
      focusSpecimen(nextId);
    } else {
      setRemoval(null);
    }
    setDraft(next);
    setDirty(true);
    setSaveFailure(undefined);
    setSpecimenAction(null);
  }

  function undoRemoval() {
    if (!removal) return;
    setDraft(removal.draft);
    setSelectedId(removal.selectedId);
    setDirty(removal.dirty);
    setRemoval(null);
    focusSpecimen(removal.selectedId);
  }

  useEffect(() => {
    if (!dirty || !access.registerSignOut) return;
    return access.registerSignOut({
      canSave: writable && !busy && revision !== undefined && canReadReports,
      async save() {
        if (activeRequest.current || !writable || !canReadReports || revision === undefined) return false;
        if (patientFormGuard.current && !await patientFormGuard.current()) return false;
        let saved = false;
        await perform(async () => { await saveWorkingCopy(); saved = true; });
        return saved;
      },
    });
  });

  function openShellModal(next: "settings" | "library") {
    if (!activeRequest.current && !decisionResolver.current && !modal && !target) setModal(next);
  }

  if (storage === "temporary" && !access.can("temporary.use")) return <ApplicationShell
    route={route} openSettings={() => openShellModal("settings")}>
    <main className="workspace" id="workspace" tabIndex={-1}>
    <h1>Temporary workspace access unavailable</h1>
    <p>Your current permissions no longer allow access to this workspace.</p>
    {modal === "settings" && <PersonalSettings close={close} />}
  </main></ApplicationShell>;

  if (view === "report" && !canReadReports) return <ApplicationShell
    route={route} navigate={next => void navigate(next)} openSettings={() => openShellModal("settings")}>
    <main className="workspace" id="workspace" tabIndex={-1}>
    <h1>Report access unavailable</h1>
    <p>Your current permissions no longer allow access to this report.</p>
    <button className="button secondary" onClick={() => void navigate({ page: "home" })}>Back to workspace</button>
    {modal === "settings" && <PersonalSettings close={close} />}
  </main></ApplicationShell>;

  const assignee = canonicalCase?.assigned_pathologist_id === undefined
    ? reportAccess?.assigned_pathologist_id : canonicalCase.assigned_pathologist_id;
  const assigneeName = canonicalCase?.assigned_pathologist_name ?? reportAccess?.assigned_pathologist_name;
  const assignmentLabel = !assignee ? "Unassigned" :
    assignee === access.id ? `Assigned to you${assigneeName ? ` (${assigneeName})` : ""}` : `Assigned to ${assigneeName ?? "another pathologist"}`;
  const canClaim = persistent && !assignee && reportAccess?.can_claim && access.can("case.handover") && canonicalCase;
  const outsideWorkflow = reportAccess?.status && !["draft", "in_progress", "ready_for_review", "amendment_in_progress", "addendum_in_progress"].includes(reportAccess.status);
  const readOnlyReason = reportAccess?.has_authorized_snapshot && !revisionMetadata ? "Authorized report. This report is read-only."
    : outsideWorkflow ? "Read-only. This report is outside its editable workflow."
    : !access.can("draft.edit") ? "Read-only. Your permissions do not allow editing this report."
      : choseReadOnly ? "Read-only. You chose to open this report without editing."
      : reportAccess?.can_edit === false && !assignee ? "Read-only. This case is unassigned."
        : reportAccess?.can_edit === false && assignee !== access.id ? `Read-only. ${assignmentLabel}.`
          : "Read-only. Editing access is unavailable.";

  function synchronizeAssignment(record: PersistentCase, assignment: Assignment) {
    setReports(current => current.map(item => item.id === record.report_id ? { ...item, ...assignment } : item));
    setRecent(current => current.map(item => item.id === record.report_id ? { ...item, ...assignment } : item));
    setPreparedCase(current => current?.id === record.id ? { ...current, ...assignment } : current);
    if (canonicalCase?.id !== record.id) return;
    setCanonicalCase(current => current?.id === record.id ? { ...current, ...assignment } : current);
    setReportAccess(current => current?.case_id === record.id ? { ...current, ...assignment } : current);
    if (record.assigned_pathologist_id === access.id &&
        record.assigned_pathologist_id !== assignment.assigned_pathologist_id) letGo();
  }

  const claim = canClaim && <Button size="compact" variant="outlined" disabled={busy || dirty} onClick={() => void perform(async () => {
    const assignment = await put<Assignment>(persistentPath(`/cases/${canonicalCase.id}/assignment`), {
      expected_pathologist_id: null, pathologist_id: access.id,
    });
    synchronizeAssignment(canonicalCase, assignment);
    await loadPersistentReport(canonicalCase.report_id, canonicalCase.id, false);
  })}>Claim case</Button>;

  const canFinalize = persistent && reportAccess?.can_finalize && writable && lease && revision !== undefined;

  const editorDraft = route.page === "report" && draft?.reportId === route.id && access.available ? draft : null;
  const editorBusy = busy && !backgroundSave.current && !savingManually;
  const currentAuthorizedVersion = revisionMetadata ? reportAccess?.current_issued_version_id : undefined;
  const selectableVersions = !canReadHistory && issuedVersions.length > 0;
  const startRevision = reportAccess?.can_start_revision && reportAccess.current_issued_version_id;
  const revisionFollowup = followup.length > 0;
  const discardRevisionAvailable = revisionMetadata && writable;
  const discardDraftAvailable = persistent && writable && !reportAccess?.has_authorized_snapshot;
  const hasReportOverflow = Boolean(currentAuthorizedVersion || selectableVersions || startRevision ||
    revisionFollowup || discardRevisionAvailable || discardDraftAvailable);

  const reportHeader = editorDraft && draft &&
      <ReportEditorHeader key={draft.reportId} scope={reportHeaderScope} draft={draft} status={reportAccess?.status}
        openCases={() => void navigate({ page: "reports" })} contextOpen={editorContext.open}
        toggleContext={editorContext.toggle} disabled={editorBusy} actions={<>
          <Button size="compact" variant="contextual" icon="eye" aria-label={revisionMetadata ? "Preview working revision" : "Preview report"} onClick={() => {
            setPreviewVersion(!revisionMetadata ? reportAccess?.current_issued_version_id ?? undefined : undefined);
            setModal("preview");
          }}>Preview</Button>
          {persistent && canReadHistory && <Button size="compact" variant="contextual" icon="history" onClick={() => setHistoryOpen(true)}>History</Button>}
        </>} overflow={hasReportOverflow && <>
          {currentAuthorizedVersion && <Button size="compact" variant="contextual" onClick={() => {
            setPreviewVersion(currentAuthorizedVersion); setModal("preview");
          }}>Current authorized report</Button>}
          {selectableVersions && <Field label="Issued version"><select value="" onChange={event => {
            if (event.target.value) { setPreviewVersion(event.target.value); setModal("preview"); }
          }}><option value="">Select a version</option>{issuedVersions.map(item =>
            <option key={item.id} value={item.id}>Version {item.version_number}</option>)}</select></Field>}
          {startRevision && <>
            <Button size="compact" variant="contextual" onClick={() => setStartingRevision("amendment")}>Amend report</Button>
            <Button size="compact" variant="contextual" onClick={() => setStartingRevision("addendum")}>Add addendum</Button>
          </>}
          {revisionFollowup && <Button size="compact" variant="contextual" onClick={() => {
            setFollowupTarget(undefined); setFollowupMode("history"); setShowFollowup(true);
          }}>Revision follow-up</Button>}
          {discardRevisionAvailable && <Button size="compact" variant="outlined" onClick={() => setDiscardRevision(true)}>
            Discard {revisionMetadata.revision_type}</Button>}
          {revisionMetadata?.revision_type === "amendment" && writable && <Button size="compact" variant="contextual" disabled={dirty || busy}
            onClick={() => void perform(async () => setCanonicalReview(
              await api<CanonicalRevisionReview>(`${reportPath(draft.reportId)}/revisions/canonical-review`)
            ))}>Review current record details</Button>}
          {discardDraftAvailable &&
            <Button size="compact" variant="destructive" disabled={busy} onClick={() => setModal("discardDraft")}>Discard working draft</Button>}
        </>} />;

  return <DecisionContext.Provider value={decide}>
    <ApplicationShell route={route} navigate={next => void navigate(next)} openSettings={() => openShellModal("settings")}
      openTemplates={() => openShellModal("library")} editorNavigation={view === "report"} reportHeader={reportHeader}>
    <main className={editorDraft ? "workspace report-writing-workspace" : "workspace"} id="workspace" tabIndex={-1} ref={shortcutScope}>
      {!editorDraft &&
      <div className={view === "report" ? "workspace-heading report-workspace-heading" :
        view === "reports" ? "workspace-heading cases-heading" : "workspace-heading"}>
        <PageHeader icon={view === "reports" ? "cases" : view === "home" ? "home" : view === "search" || view === "patient" ? "patients" : "file"}
          title={view === "search" ? "Patients" : view === "patient" && patient ? patientName(patient) || patient.laboratory_identifier
            : view === "report" ? "Case overview" : view === "missing" ? "Page unavailable"
            : view === "home" ? "Home" : "Cases"}
          parent={view === "report" ? { label: "Cases", href: destinationUrl({ page: "reports" }),
            open: () => void navigate({ page: "reports" }) } : view === "patient" ? { label: "Patients",
            href: destinationUrl({ page: "search" }), open: () => void navigate({ page: "search" }) } : undefined}
          current={view === "report" ? canonicalCase?.accession_number : undefined} />
        {view === "reports" && registryAccess && access.can("case.register") && access.available &&
          (persistent || storage === "temporary") && <Button variant="primary" icon="plus" disabled={busy}
            onClick={() => { setError(""); setModal("pickPatient"); }}>New case</Button>}
        {view === "search" && access.can("case.register") && <button className="button primary"
          type="button" onClick={openNew} disabled={busy}><Icon name="plus" size={17} /> New case</button>}
      </div>}
      {!(persistent && editorDraft) && (view !== "reports" || !persistent) && <div className="session-notice"><Icon name="info" size={17} />
        {persistent ? <p><strong>PostgreSQL storage.</strong> Confirmed saves persist across restarts. Use synthetic data only.</p>
          : storage === "temporary" ? <p><strong>Temporary session.</strong> Use synthetic data only. Patients and saved reports are lost when the backend restarts.</p>
          : <p>{storage === "checking" ? "Checking storage readiness…" : new URLSearchParams(location.search).get("storage") === "temporary"
            ? "Temporary storage is unavailable. Start the dedicated temporary workspace with the Windows launcher, then retry."
            : "Persistent storage is unavailable. Start PathoDesk with the Windows launcher, then retry."}
            {storage === "unavailable" && <button className="button secondary compact" onClick={() => setStorage("checking")}>Retry connection</button>}</p>}</div>}
      {(view === "search" || visitedSearch) && (storage === "persistent" || storage === "temporary") &&
        <div hidden={view !== "search"}><PatientSearch persistent={persistent} active={view === "search"} select={openPatient} register={suggestion => {
        setRegistrationSuggestion(suggestion);
        setModal("register");
      }} /></div>}
      {view === "patient" && patient && <PatientRecordView patient={patient} reports={access.can("case.read") ? reports : []} edit={() => setModal("editPatient")}
        create={openNew} open={canReadReports ? openReport : openCasePreparation}
        assign={access.managed && persistent && access.can("case.handover") ? id => void perform(async () => {
          setAssignmentCase(await api<PersistentCase>(persistentPath(`/cases/${id}`)));
        }) : undefined} back={() => void navigate({ page: "search" })} busy={busy}
        loadMore={persistent && moreCases ? () => void perform(async () => {
          const page = await patientCases(patient.id, caseOffset);
          setReports(previous => [...previous, ...page.filter(item => !previous.some(existing => existing.id === item.id))]);
          setCaseOffset(caseOffset + page.length);
          setMoreCases(page.length === casePageSize);
        }) : undefined} />}
      {!modal && !(view === "report" && saveFailed) && <ErrorText message={error} />}
      {view === "report" && !draft && canonicalCase && <section className="panel form-stack">
        <h2 className="editor-accession">{canonicalCase.accession_number}</h2>
        <ReportStatusBadge status={canonicalCase.report_status} />
        <p>{assignmentLabel}</p>
        <p>No working draft has been created.</p>
        {claim}
        {choseReadOnly && <button className="button secondary" onClick={() => void perform(() =>
          loadPersistentReport(canonicalCase.report_id, canonicalCase.id, false, undefined, true))}>Edit report</button>}
        {!canClaim && reportAccess?.can_edit === false && <p role="status">{readOnlyReason}</p>}
      </section>}
      {view === "report" && saveFailed && <InlineFeedback meaning={unconfirmedSave.current || needsReload ? "warning" : "error"}
        title={unconfirmedSave.current ? "Save could not be confirmed" : "Changes could not be saved"}>
        {saveFailure?.reason && <p>{saveFailure.reason}</p>}
        {error.startsWith("The saved draft has changed.") && <p>The saved draft has changed. Review the saved version.</p>}
        <p>Your edits remain in this editor. {writable ? "Use Save to try again." : "Review the saved draft or restore editing access before continuing."}</p>
      </InlineFeedback>}
      {persistent && view === "report" && draft && !writable && <div className="workspace-actions editor-actions report-recovery">
        <p role="status">{readOnlyReason}</p>
          {!lease && !needsReload && reportAccess?.can_edit !== false && <button className="button secondary" disabled={busy}
            onClick={() => void perform(() => refreshEditing(false, true))}>{choseReadOnly ? "Edit report" : "Retry editing"}</button>}
          {!reportAccess?.has_authorized_snapshot && <>
            <button className="button secondary" disabled={busy} onClick={() => void perform(reviewSavedDraft)}>Preview saved version</button>
            <button className="button secondary" disabled={busy} onClick={() => void perform(() => refreshEditing(true))}>Reopen saved draft</button>
          </>}
      </div>}
      {view === "missing" && <p>Use Cases or Patients to open a workspace.</p>}
      {persistent && registryAccess && access.available && <CasesRegistry key={access.scope}
        active={view === "reports" && !preparedCase} restore={scrollPositions.current.get("/cases") ?? 0}
        navigation={{ patient: openPatient, report: openReport, prepare: id => void perform(async () => {
          setPreparedCase(await api<PersistentCase>(persistentPath(`/cases/${id}?intent=open`)));
        }) }} />}
      {view === "reports" && persistent && !registryAccess && <p role="alert">Case access denied.</p>}
      {view === "reports" && storage === "temporary" && <p>Use Patients to find cases in this temporary session.</p>}
      {view === "home" && <section className="panel welcome" aria-labelledby="welcome-title">
        <span className="welcome-icon section-icon"><Icon name="file" size={28} /></span>
        <h2 id="welcome-title">{canReadReports ? "Start a pathology report" : "Prepare a case"}</h2>
        <p>{persistent ? "Find a patient to open a registered report or register a new synthetic case."
          : "Create a draft for a synthetic case or open an example with two specimens."}</p>
        <div className="welcome-actions">
          {access.can("case.register") && <button className="button primary" onClick={openNew}
            disabled={busy || storage === "checking" || storage === "unavailable"}><Icon name="plus" size={16} /> New case</button>}
          {canReadReports && storage === "temporary" && <button className="button secondary" onClick={openExample} disabled={busy}>Open synthetic example <Icon name="arrow" size={16} /></button>}
        </div>
      </section>}
      {canSeeRecent && <div hidden={view !== "home"}><RecentReports entries={recent} storage={storage} active={view === "home"}
        dirtyId={dirty ? draft?.reportId : undefined} open={openReport} patient={openPatient}
        clear={persistent && access.managed ? clearRecent : undefined} /></div>}
      {view === "report" && removal && <div className="specimen-undo">
        <p role="status">Specimen removed. Undo is available until the next draft edit.</p>
        <button type="button" className="button secondary" onClick={undoRemoval} disabled={!writable || busy}>Undo removal</button>
      </div>}
      {view === "report" && draft && followup.filter(item => item.urgent_pending).map(item => {
        return <div key={item.revision_id} className="session-notice revision-warning" role="status">
          <p>Urgent correction outstanding.{item.warning_outstanding === false && " Urgent safety communication documented."}</p>
          {!item.correction_in_progress && reportAccess?.can_start_revision && <button className="button secondary compact"
            onClick={() => { setResumeConcern(item); setStartingRevision("amendment"); }}>Resume amendment</button>}
          <button className="button secondary compact" onClick={() => {
            setFollowupTarget(item.revision_id); setFollowupMode("error_warning"); setShowFollowup(true);
          }}>Record urgent safety communication</button>
        </div>;
      })}
      {view === "report" && draft && !revisionMetadata && !reportAccess?.working_revision_active &&
        followup.filter(item => item.issued_version_id && item.notification_outstanding).map(item =>
          <div key={item.revision_id} className={item.impact === "urgent" ? "session-notice revision-warning" : "workspace-actions editor-actions"}
            role="status">
            <p>{followup.some(concern => concern.correction_version_id === item.issued_version_id) &&
              <>Corrected report issued — clinician notification outstanding.<br /></>}
              Clinician notification outstanding — Version {item.version_number}.</p>
            <button className="button secondary compact" onClick={() => {
              setFollowupTarget(item.revision_id); setFollowupMode("issued_revision"); setShowFollowup(true);
            }}>Document notification</button>
          </div>)}
      {view === "report" && draft && !access.can("report.authorize") && reportAccess?.urgent_warning &&
        <p role="status" className="session-notice revision-warning">Urgent correction outstanding.</p>}
      {editorDraft && draft && <div className="report-writing-grid" ref={reportGrid} data-context-wide={editorContext.wide}
        tabIndex={editorContext.wide ? undefined : 0} role="region" aria-label="Report content"
        data-context-inline={editorContext.wide && editorContext.open} inert={editorBusy}>
        <ReportContext key={draft.reportId} draft={draft} open={editorContext.open} close={editorContext.toggle} persistent={persistent} readOnly={!writable || !!revisionMetadata}
          correctCase={() => { caseFormBase.current = canonicalCase; setModal("correctCase"); }}
          openPatient={!access.can("patient.read") || (revision === undefined && !reportAccess?.has_authorized_snapshot)
            ? undefined : () => openPatient(draft.patientId)}
          assignment={<>
            <p className="report-context-value">{assignmentLabel}</p>
            {claim}
            {persistent && canonicalCase && access.managed && reportAccess?.can_assign !== false &&
              (access.can("case.assign") || access.can("case.handover")) &&
              <Button size="compact" variant="outlined" disabled={dirty || busy}
                onClick={() => setAssignmentCase(canonicalCase)}>Case assignment</Button>}
          </>} />
        <div className="report-writing" ref={writingScroll} tabIndex={editorContext.wide ? 0 : undefined} role="region" aria-label="Clinical writing">
          {revisionMetadata?.revision_type === "amendment" && !!draft.carriedFindings?.length &&
            <section className="panel form-stack"><h2>Supplementary findings</h2>{draft.carriedFindings.map(item => {
              const provenance = priorAddenda?.find(entry => entry.number === item.number);
              return <div key={item.number} className="form-stack">
                {provenance && <p>Historical Addendum {item.number} · {provenance.name} · {provenance.authorized_at.slice(0, 10)}</p>}
                {item.removal_reason ? <p>Marked for removal · {item.removal_reason}</p> :
                  <Field label={`Findings from Addendum ${item.number}`}><ResizableTextarea rows={4} resizeContext={draft.reportId} readOnly={!writable} value={item.text}
                    onChange={event => { const text = event.target.value; update(current => ({ ...current,
                      carriedFindings: current.carriedFindings?.map(entry => entry.number === item.number ? { ...entry, text } : entry),
                    })); }} /></Field>}
                {writable && <div><button className="button secondary compact" onClick={() => {
                  if (item.removal_reason) update(current => ({ ...current,
                    carriedFindings: current.carriedFindings?.map(entry => entry.number === item.number ? { ...entry, removal_reason: null } : entry),
                  }));
                  else { setRemovalReason(""); setRemoveFinding(item.number); }
                }}>{item.removal_reason ? "Keep supplementary finding" : "Remove supplementary finding"}</button></div>}
              </div>;
            })}</section>}
          {revisionMetadata?.revision_type === "addendum" && <section className="panel form-stack">
            <h2>Supplementary findings</h2>
            <Field label="Supplementary findings"><ResizableTextarea rows={4} resizeContext={draft.reportId} readOnly={!writable} value={draft.supplementaryFindings ?? ""}
              onChange={event => { const value = event.target.value; update(current => ({ ...current, supplementaryFindings: value })); }} /></Field>
          </section>}
          <ReportEditor readOnly={!writable || revisionMetadata?.revision_type === "addendum"} managedIdentity={persistent && access.managed} draft={draft} selected={selected} update={update}
            specimenWorkspace={findings => <SpecimenWorkspace draft={draft} selected={selected} focusRequest={specimenFocus} select={setSelectedId} update={update} catalog={catalog}
            persistent={persistent} registered={registered} readOnly={!writable || !!revisionMetadata}
            registerSpecimen={persistent && !registered && selected ? () => setModal("registerSpecimen") : undefined}
            correctSpecimen={registered ? () => { specimenFormBase.current = selected; setModal("correctSpecimen"); } : undefined}
            reorder={registered ? direction => {
              const ids = canonicalCase?.specimens.map(item => item.id) ?? [];
              const index = ids.indexOf(selectedId), next = index + direction;
              if (index < 0 || next < 0 || next >= ids.length) return;
              [ids[index], ids[next]] = [ids[next], ids[index]];
              void perform(() => mutatePersistent(access => put<PersistentDraft>(persistentPath(`/cases/${draft.caseId}/specimen-order`),
                { ...access, specimen_ids: ids })));
            } : undefined}
            add={() => setModal("specimen")} onSpecimenAction={(id, action) => setSpecimenAction({ id, action })}
            >{findings}</SpecimenWorkspace>}
            acknowledgeDiagnosis={persistent ? () => void perform(() => mutatePersistent(access =>
              post<PersistentDraft>(`${reportPath(draft.reportId)}/draft/diagnosis-review/acknowledge`, access))) : undefined}
            onTemplate={section =>
            setTarget({ specimenId: selected?.id ?? "", section })} />
        </div>
      </div>}
      {editorDraft && draft && <ReportActionFooter status={<OperationStatus meaning={savingManually || backgroundSave.current ? "pending" : saveFailed ? (unconfirmedSave.current ? "warning" : "error") :
          !writable ? "neutral" : dirty || !savedNotice ? "neutral" : "success"} announce={!saveFailed || savingManually || backgroundSave.current}>
          {savingManually || backgroundSave.current ? "Saving…" : saveFailed ? unconfirmedSave.current ? "Save could not be confirmed" : "Save failed" :
            !writable ? "Editing unavailable" : dirty ? "Unsaved changes" : savedNotice ? persistent ? "All changes saved" : "Saved for this session." : "No unsaved changes"}
        </OperationStatus>}>
          {revision !== undefined && <Button size="compact" variant={canFinalize ? "contextual" : "primary"} icon="save" onClick={save}
            aria-label={persistent ? "Save draft" : "Save for this session"} disabled={!writable} pending={savingManually}
            feedback={{ confirmed: !persistent && showManualSaveAcknowledgment, pendingLabel: "Saving…", confirmedLabel: "Saved" }}
            aria-disabled={!saveAvailable || backgroundSave.current} shortcut={shortcuts.saveDraft}>Save</Button>}
          {persistent && writable && reportAccess?.can_manage_review && lease && revision !== undefined &&
            ["draft", "in_progress", "ready_for_review"].includes(reportAccess.status ?? "") &&
            <Button size="compact" variant="outlined" disabled={busy || dirty || backgroundSave.current}
              onClick={() => void perform(async () => {
                const status = reportAccess.status === "ready_for_review" ? "draft" : "ready_for_review";
                const record = await put<PersistentDraft>(persistentPath(`/reports/${draft.reportId}/status`),
                  { status, revision, lease_id: lease.lease_id });
                applyReportStatus(record);
              })}>{reportAccess.status === "ready_for_review" ? "Return to Draft" : "Mark ready for review"}</Button>}
          {canFinalize &&
            <Button size="compact" variant="primary" disabled={busy || dirty || backgroundSave.current}
              onClick={() => {
                setFinalization({ reportId: draft.reportId, revision, leaseId: lease.lease_id });
                setFinalizationError(undefined);
                setPriorAddendaReviewed(false);
                setModal("finalize");
              }}>{revisionMetadata ? `Authorize ${revisionMetadata.revision_type}` : "Finalize & sign"}</Button>}
      </ReportActionFooter>}
    </main>
    {preparedCase && !specimenForCase && !assignmentCase && <Modal title="Prepare case" subtitle={preparedCase.accession_number}
      close={() => { setPreparedCase(undefined); setPreparedCaseAcknowledgment(undefined); }} size="small-modal">
      <div className="modal-scroll form-stack">
        {preparedCaseAcknowledgment === preparedCase.id && <OperationStatus meaning="success">Case created successfully.</OperationStatus>}
        <p>Received {preparedCase.date_received}</p>
        <p>{preparedCase.assigned_pathologist_id ? preparedCase.assigned_pathologist_name ?? "Assigned" : "Unassigned"}</p>
        {preparedCase.specimens.map(item => <p key={item.id}>{item.specimen_name}</p>)}
        <ErrorText message={error} />
      </div>
      <footer className="modal-footer">
        {access.can("case.assign") && <button className="button secondary" onClick={() => setAssignmentCase(preparedCase)}>Case assignment</button>}
        {access.can("case.prepare") && <button className="button primary" onClick={() => setSpecimenForCase(true)}>Register specimen</button>}
      </footer>
    </Modal>}
    {preparedCase && specimenForCase && <PersistentSpecimenForm catalog={catalog} correction={false}
      pending={busy} error={error} close={() => setSpecimenForCase(false)} submit={metadata => void perform(async () => {
        await post(persistentPath(`/cases/${preparedCase.id}/specimens`), metadata);
        setPreparedCase(await api<PersistentCase>(persistentPath(`/cases/${preparedCase.id}`)));
        setSpecimenForCase(false);
        if (patient) setReports(await patientCases(patient.id));
      })} />}
    {assignmentCase && <CaseAssignment record={assignmentCase} close={() => setAssignmentCase(undefined)} saved={assignment => {
      synchronizeAssignment(assignmentCase, assignment);
      setAssignmentCase(undefined);
      if (canonicalCase?.id === assignmentCase.id)
        void perform(() => loadPersistentReport(assignmentCase.report_id, assignmentCase.id, false));
    }} />}
    {modal === "pickPatient" && <Modal title="Select patient" close={close} width="medium">
      <div className="modal-scroll" inert={busy}>
        <PatientSearch persistent={persistent} select={id => void navigate({ page: "patient", id }, undefined, false, true)}
          register={suggestion => { setRegistrationSuggestion(suggestion); setModal("register"); }} />
      </div>
      <ErrorText message={error} />
      <footer className="modal-footer"><Button disabled={busy} onClick={close}>Cancel</Button></footer>
    </Modal>}
    {modal === "new" && patient && <NewReport close={close} create={create} pending={busy} error={error} patient={patient}
      persistent={persistent} uncertain={uncertainCase} reviewedCases={reviewedCases} open={openReport}
      acknowledge={() => { setUncertainCase(false); setReviewedCases(undefined); setError(""); }}
      reviewCases={() => void perform(async () => {
        const current = await patientCases(patient.id);
        setReviewedCases(current);
        setReports(current);
        setCaseOffset(current.length);
        setMoreCases(current.length === casePageSize);
      })} />}
    {(modal === "register" || modal === "editPatient") && <PatientForm patient={modal === "editPatient" ? patient : undefined}
      suggestion={modal === "register" ? registrationSuggestion : undefined}
      navigationGuard={patientFormGuard} close={close} saved={id => {
        notifySuccess(modal === "register"
          ? { id: `patient:${id}`, title: "Patient registered successfully." }
          : { id: crypto.randomUUID(), title: "Patient correction saved." });
        finishPatientForm(id, persistent
        ? modal === "register" ? "The patient was registered." : "The patient correction was saved."
        : undefined); }} select={finishPatientForm} persistent={persistent} />}
    {modal === "specimen" && draft && persistent && <Modal title="Add specimen" close={close} size="small-modal">
      <div className="modal-scroll"><p>Use a provisional specimen to record findings before issuing a specimen identifier.</p></div>
      <footer className="modal-footer">
        <button className="button secondary" onClick={() => setModal("directSpecimen")}>Register specimen now</button>
        <button className="button primary" onClick={() => {
          let index = 1;
          while (draft.specimens.some(item => item.identifier === `Provisional ${index}`)) index++;
          const item = blankSpecimen(crypto.randomUUID(), `Provisional ${index}`);
          update(previous => ({ ...previous, specimens: [...previous.specimens, item] }));
          setSelectedId(item.id);
          close();
        }}>Add provisional specimen</button>
      </footer>
    </Modal>}
    {modal === "specimen" && draft && !persistent && <AddSpecimen close={close} specimens={draft.specimens} add={specimen => {
      update(previous => ({ ...previous, specimens: [...previous.specimens, specimen] }));
      setSelectedId(specimen.id); close();
    }} />}
    {modal === "correctCase" && draft && !persistent && <Modal title="Edit case details" close={close} size="small-modal">
      <form onSubmit={event => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        update(previous => ({ ...previous, accession: String(values.get("accession") ?? ""),
          requestingService: String(values.get("service") ?? ""), requestingPhysician: String(values.get("physician") ?? ""),
          dateReceived: String(values.get("received") ?? "") }));
        close();
      }}>
        <div className="modal-scroll form-stack">
          <Field label="Accession number"><input name="accession" defaultValue={draft.accession} /></Field>
          <Field label="Requesting service"><input name="service" list="temporary-requesting-services" defaultValue={draft.requestingService} /></Field>
          <datalist id="temporary-requesting-services">{requestingServices.map(service => <option key={service} value={service} />)}</datalist>
          <Field label="Requesting physician"><input name="physician" defaultValue={draft.requestingPhysician} /></Field>
          <Field label="Date received"><input name="received" type="date" defaultValue={draft.dateReceived} /></Field>
        </div>
        <footer className="modal-footer"><button type="button" className="button secondary" onClick={close}>Cancel</button>
          <button className="button primary">Apply case details</button></footer>
      </form>
    </Modal>}
    {modal === "correctCase" && draft && canonicalCase && <Modal title="Correct case details" close={close} size="small-modal">
      <form onSubmit={event => {
        event.preventDefault();
        const values = caseFormValues(event.currentTarget);
        if (caseFormBase.current) {
          if (("referring_organization_name" in values &&
                caseFormBase.current.organization_id !== canonicalCase.organization_id) ||
              ("requesting_physician" in values && !("requesting_physician_id" in values) &&
                caseFormBase.current.requesting_physician_id !== canonicalCase.requesting_physician_id)) {
            setError("The referral association has changed. Reopen Correct case details to review it before editing its recorded name.");
            return;
          }
          for (const key of ["date_received", "requesting_service", "requesting_physician", "requesting_physician_id", "organization_id"] as const) {
            if ((key.startsWith("requesting_physician") && values.new_requesting_physician)
                || (key === "organization_id" && values.new_referring_organization)) continue;
            if (key in values && (values[key] ?? null) === (caseFormBase.current[key] ?? null)) values[key] = canonicalCase[key];
          }
        }
        void mutateForm(async access => {
          await put(persistentPath(`/cases/${draft.caseId}`), {
            ...values, expected_modified_at: canonicalCase.modified_at,
            lease_id: access.lease_id, draft_revision: access.revision,
          });
          return readCommittedDraft("The case correction was saved.");
        });
      }}>
        <div className="modal-scroll form-stack">
          <Field label="Date received"><input name="date_received" type="date" required defaultValue={canonicalCase.date_received} /></Field>
          <Field label="Requesting service"><input name="requesting_service" defaultValue={canonicalCase.requesting_service ?? ""} /></Field>
          <ReferralFields current={canonicalCase} />
          <ErrorText message={error} />
          {recoveryPanel}
        </div>
        <footer className="modal-footer"><button type="button" className="button secondary" onClick={close}>Cancel</button>
          <button className="button primary" disabled={busy || Boolean(formRecovery) || !writable}>Save correction</button></footer>
      </form>
    </Modal>}
    {draft && (modal === "correctSpecimen" || modal === "registerSpecimen" || modal === "directSpecimen") &&
      <PersistentSpecimenForm specimen={modal === "directSpecimen" ? undefined : selected} catalog={catalog}
        correction={modal === "correctSpecimen"} pending={busy} error={error} close={close} recovery={recoveryPanel}
        submit={metadata => void mutateForm(async access => {
          if (modal === "directSpecimen") {
            const created = await post<{ id: string }>(persistentPath(`/cases/${draft.caseId}/specimens`),
              { ...metadata, lease_id: access.lease_id, draft_revision: access.revision });
            const result = await readCommittedDraft("The specimen was registered.");
            setSelectedId(created.id);
            return result;
          }
          if (!selected) throw new Error("Select a specimen first.");
          if (modal === "registerSpecimen") {
            return post<PersistentDraft>(`${reportPath(draft.reportId)}/draft/specimens`,
              { ...metadata, ...access, provisional_id: selected.id });
          }
          const path = persistentPath(`/cases/${draft.caseId}/specimens/${selected.id}`);
          const correction = { ...metadata } as Record<string, unknown>;
          const previous = specimenFormBase.current;
          if (previous) {
            const identityKeys = ["specimen_name", "template_specimen_name", "specimen_type", "anatomical_source"] as const;
            if (identityKeys.every(key => correction[key] === previous[key])) {
              for (const key of identityKeys) correction[key] = selected[key];
            }
            for (const key of ["collection_date", "fixative_preservation"] as const) {
              if ((correction[key] || null) === (previous[key] || null)) correction[key] = selected[key] || null;
            }
          }
          try { return await put<PersistentDraft>(path, { ...correction, ...access }); }
          catch (cause) {
            if (!(cause instanceof ApiError) || (cause.detail as { code?: string })?.code !== "confirm_specimen_identity_change") throw cause;
            if (await decide({ title: "Change specimen identity",
              message: "Changing the specimen name may affect the applicability of its existing findings and templates.",
              actions: [{ label: "Keep findings for review", value: "continue" }],
            }) !== "continue")
              throw new Error("Specimen correction cancelled.");
            return put<PersistentDraft>(path, { ...correction, ...access, confirm_identity_change: true });
          }
        })} />}
    {draft && startingRevision && reportAccess?.current_issued_version_id && <StartReportRevision kind={startingRevision}
      reportId={draft.reportId} base={reportAccess.current_issued_version_id} concern={resumeConcern}
      close={() => { setStartingRevision(undefined); setResumeConcern(undefined); }}
      started={record => {
        rememberLease(draft.reportId, record.lease);
        setReportAccess(current => current ? { ...current, working_revision_active: true, can_finalize: true, can_edit: true,
          can_start_revision: false } : current);
        applyPersistentDraft(record);
        setStartingRevision(undefined);
        setResumeConcern(undefined);
        void api<RevisionFollowup[]>(`${reportPath(draft.reportId)}/revision-followup`).then(setFollowup).catch(() => undefined);
        if (reportAccess.current_issued_version_id)
          void revisionDocuments(draft.reportId, reportAccess.current_issued_version_id).then(document =>
            setPriorAddenda([...(document.carried_findings ?? []), ...(document.addenda ?? [])])).catch(() => undefined);
      }} />}
    {draft && showFollowup && <ReportRevisionFollowup reportId={draft.reportId} items={followup} preferred={followupTarget} mode={followupMode}
      refresh={async () => setFollowup(await api<RevisionFollowup[]>(`${reportPath(draft.reportId)}/revision-followup`))}
      close={() => setShowFollowup(false)} />}
    {draft && notificationPrompt && <Modal
      title={notificationPrompt.revision_metadata?.revision_type === "amendment" ? "Amendment successfully authorized" : "Addendum successfully authorized"}
      close={() => setNotificationPrompt(undefined)}>
      <div className="modal-scroll form-stack">
        <p>Version {notificationPrompt.version_number}</p>
        {notificationPrompt.draft.case.requesting_physician && <p>Requesting physician: {notificationPrompt.draft.case.requesting_physician}</p>}
        {(notificationPrompt.draft.case.requesting_service || notificationPrompt.referring_organization_name) &&
          <p>{[notificationPrompt.draft.case.requesting_service, notificationPrompt.referring_organization_name].filter(Boolean).join(" · ")}</p>}
        <p>This revision has been classified as an urgent patient safety concern. Please notify the requesting clinician and document the communication.</p>
      </div>
      <footer className="modal-footer">
        <button className="button secondary" disabled={busy} onClick={() => setNotificationPrompt(undefined)}>Document later</button>
        <button className="button primary" disabled={busy} onClick={() => void perform(async () => {
          const items = await api<RevisionFollowup[]>(`${reportPath(draft.reportId)}/revision-followup`);
          const issued = items.find(item => item.issued_version_id === notificationPrompt.version_id);
          if (!issued) throw new Error("The issued revision's notification details are unavailable.");
          setFollowup(items);
          setFollowupTarget(issued.revision_id);
          setFollowupMode("issued_revision");
          setShowFollowup(true);
          setNotificationPrompt(undefined);
        })}>Document notification</button>
      </footer>
    </Modal>}
    {removeFinding !== undefined && <Modal title="Remove supplementary finding" close={() => setRemoveFinding(undefined)}>
      <div className="modal-scroll form-stack"><p>The previous issued addendum remains in the historical record.</p>
        <Field label="Reason for removal" required><textarea maxLength={4000} value={removalReason}
          onChange={event => setRemovalReason(event.target.value)} /></Field>
      </div>
      <footer className="modal-footer"><button className="button secondary" onClick={() => setRemoveFinding(undefined)}>Cancel</button>
        <button className="button primary" disabled={!writable || !removalReason.trim()} onClick={() => {
          update(current => ({ ...current, carriedFindings: current.carriedFindings?.map(item =>
            item.number === removeFinding ? { ...item, removal_reason: removalReason.trim() } : item) }));
          setRemoveFinding(undefined);
        }}>Confirm removal</button></footer>
    </Modal>}
    {draft && canonicalReview && lease && revision !== undefined && <Modal title="Review current record details"
      subtitle={draft.accession} close={() => setCanonicalReview(undefined)}>
      <div className="modal-scroll form-stack">
        <p>Including these corrections updates the amendment only. The previous authorized report and the patient and case records retain their own history.</p>
        {canonicalReview.identity_differences && <p role="alert">Specimen identity or membership differs from the issued report.
          This review preserves the original specimen identities and membership.</p>}
        {!canonicalReview.changes.length && <p>No eligible corrections are available.</p>}
        {canonicalReview.changes.map(change => <section className="form-stack" key={change.field}>
          <strong>{change.field.replaceAll("_", " ")}</strong>
          <dl className="field-pair"><div><dt>Previous</dt><dd>{JSON.stringify(change.previous)}</dd></div>
            <div><dt>Current</dt><dd>{JSON.stringify(change.new)}</dd></div></dl>
        </section>)}
      </div>
      <footer className="modal-footer">
        <button className="button secondary" onClick={() => setCanonicalReview(undefined)}>Close</button>
        <button className="button primary" disabled={!canonicalReview.changes.length || busy || dirty}
          onClick={() => void perform(async () => {
            const updated = await post<PersistentDraft>(`${reportPath(draft.reportId)}/revisions/canonical-review`,
              { lease_id: lease.lease_id, revision, review_token: canonicalReview.review_token });
            applyPersistentDraft(updated);
            setCanonicalReview(undefined);
          })}>Include reviewed corrections</button>
      </footer>
    </Modal>}
    {draft && discardRevision && revisionMetadata && lease && revision !== undefined && <Modal
      title={`Discard ${revisionMetadata.revision_type}`} subtitle={draft.accession} close={() => setDiscardRevision(false)}>
      <div className="modal-scroll form-stack"><p>The authorized report and recorded follow-up will remain available.</p></div>
      <footer className="modal-footer">
        <button className="button secondary" onClick={() => setDiscardRevision(false)}>Cancel</button>
        <button className="button primary" disabled={busy} onClick={() => void perform(async () => {
          await api(`${reportPath(draft.reportId)}/revisions`, { method: "DELETE", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ revision, lease_id: lease.lease_id }) });
          leaseRef.current = undefined; setLease(undefined); setDiscardRevision(false);
          await loadPersistentReport(draft.reportId, draft.caseId, false);
        })}>Discard {revisionMetadata.revision_type}</button>
      </footer>
    </Modal>}
    {modal === "finalize" && draft && finalization && <Modal title={revisionMetadata ? `Authorize ${revisionMetadata.revision_type}` : "Finalize & sign"} subtitle={draft.accession}
      close={() => { if (!busy) returnToEditor(finalizationError); }}>
      <div className="modal-scroll form-stack">
        <p>Assigned pathologist: {assignee ? assigneeName ?? "Assigned pathologist" : "Unassigned"}</p>
        <p>Authorizing pathologist: {reportAccess?.authorizer_name}</p>
        <p>{revisionMetadata?.revision_type === "amendment" ?
          "You approve the complete revised report under your name. It will supersede the preceding report version." :
          revisionMetadata?.revision_type === "addendum" ? "You authorize the supplementary findings under your name." :
          "By finalizing this report, you confirm that you have reviewed its clinical content and approve it for release under your name."}</p>
        {revisionMetadata?.revision_type === "amendment" && !!draft.carriedFindings?.length && <label>
          <input type="checkbox" checked={priorAddendaReviewed} onChange={event => setPriorAddendaReviewed(event.target.checked)} />
          I reviewed the complete amended report, including the retained, corrected or removed supplementary findings.
        </label>}
        <p>The finalized report cannot be edited. Subsequent corrections require an amendment.</p>
        <SensitiveActionError cause={finalizationError} />
      </div>
      <footer className="modal-footer">
        <button className="button secondary" disabled={busy} onClick={() => returnToEditor(finalizationError)}>Cancel</button>
        <button className="button primary" disabled={busy || !writable || dirty ||
          (revisionMetadata?.revision_type === "amendment" && !!draft.carriedFindings?.length && !priorAddendaReviewed)} onClick={() => void perform(async () => {
          setFinalizationError(undefined);
          try {
            const document = await post<AuthorizedReportDocument>(`${reportPath(finalization.reportId)}/finalize`, {
              lease_id: finalization.leaseId, revision: finalization.revision, confirmed: true,
              ...(priorAddendaReviewed ? { prior_addenda_reviewed: true } : {}),
            });
            leaseRef.current = undefined;
            setLease(undefined);
            const status = revisionMetadata?.revision_type === "amendment" ? "amended" :
              revisionMetadata?.revision_type === "addendum" ? "appended" : "finalized";
            setReportAccess(current => current ? { ...current, status, can_edit: false, can_assign: false,
              can_claim: false, can_manage_review: false, can_finalize: false, has_authorized_snapshot: true,
              can_start_revision: true, working_revision_active: false, current_issued_version_id: document.version_id } : current);
            setCanonicalCase(current => current ? { ...current, report_status: status } : current);
            setReports(items => items.map(item => item.id === finalization.reportId ? { ...item, status } : item));
            setRecent(items => items.map(item => item.id === finalization.reportId ? { ...item, status } : item));
            setIssuedVersions(items => [{ id: document.version_id, version_number: document.version_number ?? 1 }, ...items]);
            displayAuthorized(document);
            if (document.revision_metadata?.impact === "urgent" && document.issued_at) setNotificationPrompt(document);
            void api<RevisionFollowup[]>(`${reportPath(finalization.reportId)}/revision-followup`).then(setFollowup).catch(() => undefined);
          } catch (cause) { setFinalizationError(cause); }
        })}>{revisionMetadata ? `Authorize ${revisionMetadata.revision_type}` : "Finalize & sign"}</button>
      </footer>
    </Modal>}
    {historyOpen && persistent && canReadHistory && draft && <ReportHistory key={draft.reportId}
      reportId={draft.reportId} accession={draft.accession} close={() => setHistoryOpen(false)}
      openVersion={id => setHistoryPreview({ id, draft })} />}
    {historyPreview && canReadHistory && <ReportPreview draft={historyPreview.draft} persistent finalized
      versionId={historyPreview.id} close={() => setHistoryPreview(undefined)} />}
    {modal === "preview" && draft && <ReportPreview draft={draft} close={returnToEditor} persistent={persistent}
      finalized={!!previewVersion || (reportAccess?.has_authorized_snapshot === true && !revisionMetadata)}
      versionId={previewVersion} />}
    {modal === "savedPreview" && savedPreview && <ReportPreview draft={savedPreview} close={close} persistent />}
    {modal === "discardDraft" && draft && lease && revision !== undefined && <Modal title="Discard working draft" close={close} size="small-modal">
      <div className="modal-scroll"><p>Discard all saved and unsaved content in this working draft? The registered case and specimens will remain.</p>
        <ErrorText message={error} /></div>
      <footer className="modal-footer"><button className="button secondary" onClick={close}>Cancel</button>
        <button className="button destructive" disabled={busy || !writable} onClick={() => void perform(async () => {
          await api(`${reportPath(draft.reportId)}/draft`, {
            method: "DELETE", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ lease_id: lease.lease_id, revision }),
          });
          letGo();
          setDraft(null);
          setCanonicalCase(undefined);
          setTemplateStates({});
          setDirty(false);
          setSavedNotice(false);
          setRemoval(null);
          setModal(null);
          showDestination(patient?.id === draft.patientId ? { page: "patient", id: patient.id } : { page: "search" });
        })}>Discard working draft</button></footer>
    </Modal>}
    {modal === "library" && <TemplateLibrary close={close} />}
    {specimenAction && actionSpecimen && actionSpecimen.id === selectedId && writable && !revisionMetadata && <Modal
      title={specimenAction.action === "reset" ? "Reset specimen" : "Remove specimen"}
      subtitle={[specimenLabel(actionSpecimen), actionSpecimen.specimen_name.trim()].filter(Boolean).join(" · ")}
      close={() => setSpecimenAction(null)} size="small-modal" initialFocus={cancelSpecimenAction}>
      <div className="modal-scroll">
        <p>{specimenAction.action === "reset"
          ? "Clear this specimen’s findings, optional sections, saved specimen templates and review indication. Its identity, metadata and shared report content and templates will remain."
          : "Remove this specimen, its draft findings, and its specimen-owned template forms. Shared report content, shared template forms, and other specimens will remain."}</p>
        {draft && reportTextOrNull(draft.sections.diagnosis) !== null &&
          (specimenAction.action === "remove" || hasSpecimenFindings(draft, actionSpecimen)) &&
          <p className="fine-print">The shared Diagnosis will remain and may require review.</p>}
      </div>
      <footer className="modal-footer">
        <button type="button" ref={cancelSpecimenAction} className="button secondary" onClick={() => setSpecimenAction(null)}>Cancel</button>
        <button type="button" className="button destructive" onClick={confirmSpecimenAction}>
          {specimenAction.action === "reset" ? "Reset specimen" : "Remove specimen"}
        </button>
      </footer>
    </Modal>}
    {modal === "settings" && <PersonalSettings close={close} />}
    {target && draft && access.can("template.use") && <TemplateDialog specimen={targetSpecimen} specimens={draft.specimens} section={target.section}
      current={sectionText(draft, target.specimenId, target.section)} onClose={() => setTarget(null)}
      contributions={sectionContributions(draft, target.specimenId, target.section)}
      archivedPaths={persistent ? Object.fromEntries(Object.keys(templateStates).map(id => [id,
        `${reportPath(draft.reportId)}/draft/contributions/${id}/template`])) : undefined}
      onCommit={command => {
        if (!writable || activeRequest.current) throw new Error("Editing access is unavailable.");
        const next = commitTemplate(draft, target.specimenId, target.section, command);
        setRemoval(null);
        setDraft(next);
        setDirty(true);
        setSaveFailure(undefined);
        setTarget(null);
      }} />}
    {decision && <DecisionDialog decision={decision} choose={chooseDecision} />}
    </ApplicationShell>
  </DecisionContext.Provider>;
}
