import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, post, put } from "./api";
import { acquireLease, casePageSize, patientCases, persistentPatient, persistentPath, readDraft, releaseLease, renewLease, reportPath, uncertainWrite,
  storageMode, type Lease, type PersistentCase, type PersistentDraft, type StorageMode } from "./persistence";
import {
  administrativeSexLabels, blankSpecimen, changeDraftSpecimen, commitTemplate, laboratoryIdentifierSystem, sectionContributions, sectionNames, sectionText,
  hasSpecimenFindings, normalizedSpecimenName, optionalFindings, primaryPatientIdentifier,
  reportTextOrNull, specimenIdentityChanged, updateSection,
  type Draft, type OptionalFinding, type Section, type Specimen, type SpecimenIdentity, type SpecimenName,
} from "./report";
import { TemplateDialog, type TemplateSummary } from "./TemplateDialog";
import { SearchableField, SpecimenNameField } from "./SpecimenNameField";
import { SpecimenList, specimenLabel, type SpecimenAction } from "./SpecimenList";
import { ErrorText, Field, Icon, Modal } from "./ui";
import { Logo } from "./Logo";
import { ReportPreview } from "./ReportPreview";
import { restoreDraft, serializeDraft } from "./draftSerialization";
import { PatientForm, PatientRecordView, PatientSearch, patientName, type PatientRecord, type ReportSummary, type StoredReport } from "./Patients";
import type { RegistrationSuggestion } from "./patientRegistration";

type EditorModal = "new" | "register" | "editPatient" | "specimen" | "preview" | "savedPreview" | "library" | "settings"
  | "correctCase" | "registerSpecimen" | "directSpecimen" | "correctSpecimen" | "discardDraft" | null;
const readingSizes = ["compact", "comfortable", "large", "extra-large"] as const;
type ReadingSize = typeof readingSizes[number];
const readingSizeKey = "pathodesk.report-reading-size";
const requestingServices = [
  "Gastroenterology", "General Surgery", "Visceral Surgery", "Internal Medicine", "Dermatology", "Gynecology",
  "Urology", "Oncology", "Hematology", "Pulmonology", "Ear, Nose and Throat", "Other",
];
const preservationOptions = [
  "10% neutral buffered formalin", "Formalin (unspecified)", "Fresh / unfixed", "Alcohol-based fixative",
  "Bouin solution", "Michel transport medium", "Glutaraldehyde", "Saline", "Other",
].map(name => ({ name }));

function isReadingSize(value: string | null): value is ReadingSize {
  return readingSizes.some(size => size === value);
}

function initialReadingSize(): ReadingSize {
  try {
    const saved = window.localStorage.getItem(readingSizeKey);
    if (isReadingSize(saved)) return saved;
  } catch { /* The preference remains available for the current page. */ }
  return "comfortable";
}
type DraftEditor = (edit: (draft: Draft) => Draft) => void;

function ReferringOrganization({ current }: { current?: string | null }) {
  const [organizations, setOrganizations] = useState<{ id: string; name: string }[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<{ id: string; name: string }[]>(persistentPath("/organizations?limit=100"), { signal: controller.signal })
      .then(items => { if (!controller.signal.aborted) setOrganizations(items); })
      .catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); });
    return () => controller.abort();
  }, []);
  return <>
    <Field label="Referring organization"><select name="organization_id" defaultValue={current ?? ""}>
      <option value="">Unspecified</option>
      {current && !organizations.some(item => item.id === current) && <option value={current}>Current organization</option>}
      {organizations.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
    </select></Field>
    <ErrorText message={error} />
  </>;
}

function NewReport({ close, create, pending, error, patient, persistent, uncertain, reviewCases, reviewedCases, acknowledge, open }: {
  close: () => void; create: (data: object) => void; pending: boolean; error: string; patient: PatientRecord;
  persistent: boolean; uncertain: boolean; reviewCases: () => void;
  reviewedCases?: ReportSummary[]; acknowledge: () => void; open: (id: string) => void;
}) {
  const requestId = useRef(crypto.randomUUID());
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    if (!pending && !uncertain) create(persistent ? Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value || null]))
      : { ...values, patient_id: patient.id, request_id: requestId.current });
  }
  return <Modal title="New report" subtitle={patientName(patient)} close={close} size="small-modal">
    <form onSubmit={submit}>
      <div className="modal-scroll form-stack">
        {persistent ? <>
          <Field label="Date received"><input autoFocus type="date" name="date_received" required /></Field>
          <Field label="Requesting service"><input name="requesting_service" /></Field>
          <Field label="Requesting physician"><input name="requesting_physician" /></Field>
          <ReferringOrganization />
          <Field label="External accession"><input name="external_accession" /></Field>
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

function Metadata({ draft, selected, select, update, add, catalog, onSpecimenAction, openPatient,
  persistent, registered, correctCase, registerSpecimen, correctSpecimen, reorder, readOnly }: {
  draft: Draft; selected?: Specimen; select: (id: string) => void; update: DraftEditor; add: () => void;
  onSpecimenAction: (id: string, action: SpecimenAction) => void;
  catalog: SpecimenName[];
  openPatient?: () => void;
  persistent: boolean; registered: boolean; readOnly: boolean; correctCase?: () => void; registerSpecimen?: () => void;
  correctSpecimen?: () => void; reorder?: (direction: number) => void;
}) {
  function changeIdentity(identity: SpecimenIdentity) {
    if (!selected) return;
    const needsReview = specimenIdentityChanged(selected, identity) && hasSpecimenFindings(draft, selected);
    if (needsReview && !window.confirm(
      "Changing the specimen name may affect the applicability of its existing findings and templates. Keep the existing findings for review?",
    )) return;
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
  return <aside className="metadata" aria-label="Patient and specimen information">
    <section className="panel metadata-panel">
      <header className="panel-heading"><span className="section-icon"><Icon name="user" /></span><h2>Patient information</h2></header>
      <div className="form-stack">
        <Field label="Patient identifier"><input readOnly value={primaryPatientIdentifier(draft)?.value ?? ""} /></Field>
        <Field label="Full patient name"><input readOnly value={[draft.givenNames, draft.familyName].filter(Boolean).join(" ")} /></Field>
        <div className="field-pair">
          <Field label="Date of birth"><input readOnly type="date" value={draft.birthDate} /></Field>
          <Field label="Sex (administrative)"><input readOnly value={draft.sex ? administrativeSexLabels[draft.sex] : ""} /></Field>
        </div>
        {openPatient && <button type="button" className="button secondary" onClick={openPatient}>Open patient record</button>}
      </div>
    </section>
    <section className="panel metadata-panel">
      <header className="panel-heading"><h2>Case information</h2></header>
      <div className="form-stack">
        <Field label="Accession number"><input value={draft.accession} readOnly={persistent}
          onChange={event => update(previous => ({ ...previous, accession: event.target.value }))} /></Field>
        <Field label="Requesting service"><input list="requesting-services" autoComplete="off"
          value={draft.requestingService ?? ""} readOnly={persistent}
          onChange={event => update(previous => ({ ...previous, requestingService: event.target.value }))} /></Field>
        <Field label="Requesting physician"><input value={draft.requestingPhysician ?? ""} readOnly={persistent}
          onChange={event => update(previous => ({ ...previous, requestingPhysician: event.target.value }))} /></Field>
        <Field label="Date received"><input type="date" value={draft.dateReceived ?? ""} readOnly={persistent}
          onChange={event => update(previous => ({ ...previous, dateReceived: event.target.value }))} /></Field>
        {correctCase && <button className="button secondary" disabled={readOnly} onClick={correctCase}>Correct case details</button>}
      </div>
      <datalist id="requesting-services">
        {requestingServices.map(service => <option key={service} value={service} />)}
      </datalist>
    </section>
    <section className="panel metadata-panel">
      <header className="panel-heading split-heading"><div><span className="section-icon"><Icon name="specimen" /></span>
        <h2>Specimens</h2></div><button id="add-specimen" className="button secondary compact" onClick={add} disabled={readOnly}><Icon name="plus" size={14} /> Add specimen</button></header>
      {draft.specimens.length > 0
        ? <SpecimenList specimens={draft.specimens} selectedId={selected?.id} select={select} onAction={readOnly ? undefined : onSpecimenAction} />
        : <p className="empty-note">No specimens in this draft.</p>}
      {selected && <div className="form-stack">
        <div className="field-pair">
          <Field label="Specimen identifier"><input value={selected.identifier} readOnly={persistent}
            onChange={event => updateSpecimen({ identifier: event.target.value })} /></Field>
          <Field label="Collection date"><input type="date" value={selected.collection_date} readOnly={registered || readOnly}
            onChange={event => updateSpecimen({ collection_date: event.target.value })} /></Field>
        </div>
        {registered || readOnly ? <Field label="Specimen name"><input readOnly value={selected.specimen_name} /></Field>
          : <SpecimenNameField key={selected.id} value={selected.specimen_name} catalog={catalog}
          onEdit={name => {
            const sameName = normalizedSpecimenName(name) === normalizedSpecimenName(selected.specimen_name);
            changeIdentity({ specimen_name: name, template_specimen_name: sameName ? selected.template_specimen_name : null,
              specimen_type: sameName ? selected.specimen_type : null,
              anatomical_source: sameName ? selected.anatomical_source : null });
          }}
          onSelect={entry => changeIdentity({ specimen_name: entry.name, template_specimen_name: entry.name,
            specimen_type: entry.specimen_type, anatomical_source: entry.anatomical_source })} />}
        {selected.findingsReviewRequired && <div>
          <p className="fine-print" role="status">Review retained findings for {specimenLabel(selected)}.</p>
          <button type="button" className="button secondary compact"
            disabled={readOnly} onClick={() => updateSpecimen({ findingsReviewRequired: false })}>Acknowledge review</button>
        </div>}
        {registered || readOnly ? <Field label="Fixative / preservation"><input readOnly value={selected.fixative_preservation ?? ""} /></Field>
          : <SearchableField key={`preservation-${selected.id}`} label="Fixative / preservation"
          suggestionsLabel="Preservation suggestions" value={selected.fixative_preservation ?? ""} catalog={preservationOptions}
          onEdit={name => updateSpecimen({ fixative_preservation: name })}
          onSelect={entry => updateSpecimen({ fixative_preservation: entry.name })} />}
        {registerSpecimen && <button className="button secondary" disabled={readOnly} onClick={registerSpecimen}>Register this specimen</button>}
        {correctSpecimen && <button className="button secondary" disabled={readOnly} onClick={correctSpecimen}>Correct specimen details</button>}
        {reorder && <div className="workspace-actions"><button className="button secondary" disabled={readOnly} onClick={() => reorder(-1)}>Move earlier</button>
          <button className="button secondary" disabled={readOnly} onClick={() => reorder(1)}>Move later</button></div>}
      </div>}
    </section>
  </aside>;
}

function SectionField({ section, value, change, openTemplate, onRemove, placeholder, readOnly }: {
  section: Section; value: string; change: (value: string) => void; openTemplate?: () => void;
  onRemove?: () => void; placeholder?: string; readOnly?: boolean;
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
        {openTemplate && <button className="icon-button template-trigger" type="button"
        title={`Open ${name.toLowerCase()} template`} aria-label={`Open templates for ${name}`} disabled={readOnly} onClick={openTemplate}>
        <Icon name="template" size={17} />
        </button>}
      </div>}
    </div>
    <textarea id={id} rows={section === "diagnosis" ? 3 : 2}
      placeholder={placeholder ?? `Enter ${name.toLowerCase()}…`} value={value} readOnly={readOnly}
      onChange={event => change(event.target.value)} />
  </div>;
}

function OptionalFindingField({ specimen, section, update, openTemplate, hasSavedForm, readOnly }: {
  specimen: Specimen; section: OptionalFinding; update: DraftEditor; openTemplate?: () => void; hasSavedForm: boolean; readOnly: boolean;
}) {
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

  function remove() {
    if ((value.trim() || hasSavedForm) &&
      !window.confirm(`Remove this specimen’s ${name} section, its findings and any saved template forms for this section?`)) return;
    update(previous => ({
      ...setExpanded(updateSection(previous, specimenId, section, ""), false),
      templateContributions: previous.templateContributions.filter(item =>
        item.owner.scope !== "specimen" || item.owner.specimenId !== specimenId || item.section !== section),
    }));
  }

  return expanded || value
    ? <SectionField section={section} value={value} readOnly={readOnly} openTemplate={openTemplate} onRemove={remove}
      placeholder={section === "immunohistochemistry" ? "Enter immunohistochemical findings..." : `Enter ${name.toLowerCase()} findings...`}
      change={text => update(previous => setExpanded(updateSection(previous, specimenId, section, text), true))} />
    : <button className="button report-section-toggle" type="button" disabled={readOnly} onClick={() => update(previous => setExpanded(previous, true))}>
      <Icon name="plus" size={16} /> Add {name.toLowerCase()}
    </button>;
}

function ReportEditor({ draft, selected, update, onTemplate, acknowledgeDiagnosis, readOnly }: {
  draft: Draft; selected?: Specimen; update: DraftEditor; onTemplate: (section: Section) => void;
  acknowledgeDiagnosis?: () => void; readOnly: boolean;
}) {
  function field(section: Section, withTemplate = false) {
    const specimenId = selected?.id ?? "";
    return <SectionField key={section} section={section} readOnly={readOnly} value={sectionText(draft, specimenId, section)}
      change={value => update(previous => updateSection(previous, specimenId, section, value))}
      openTemplate={withTemplate && (selected || sectionContributions(draft, specimenId, section).length)
        ? () => onTemplate(section) : undefined} />;
  }
  return <section className="panel report-editor" aria-label="Report editor">
    <header className="panel-heading"><span className="section-icon"><Icon name="file" /></span><h2>Report content</h2></header>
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
      {selected && <section className="editor-group"><h3 className="report-group-title">Specimen findings</h3>
        {field("gross_description", true)}
        {field("microscopic_description", true)}
        {optionalFindings.map(section => <OptionalFindingField key={section} specimen={selected} section={section}
          update={update} readOnly={readOnly} hasSavedForm={sectionContributions(draft, selected.id, section).length > 0}
          openTemplate={section === "immunohistochemistry" ? () => onTemplate(section) : undefined} />)}
      </section>}
      <section className="editor-group"><h3 className="report-group-title">Report details</h3>{field("comments")}
        <Field label="Reporting pathologist"><input value={draft.pathologist} readOnly={readOnly}
          onChange={event => update(previous => ({ ...previous, pathologist: event.target.value }))} /></Field>
      </section>
    </div>
  </section>;
}

export function App({ initialDraft = null }: { initialDraft?: Draft | null } = {}) {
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
  const [readingSize, setReadingSize] = useState(initialReadingSize);
  const [draft, setDraft] = useState<Draft | null>(initialDraft);
  const [view, setView] = useState<"reports" | "search" | "patient">("reports");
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
  const [error, setError] = useState("");
  const [catalog, setCatalog] = useState<SpecimenName[]>([]);
  const activeRequest = useRef(false);
  const [specimenAction, setSpecimenAction] = useState<{ id: string; action: SpecimenAction } | null>(null);
  const [removal, setRemoval] = useState<{ draft: Draft; selectedId: string; dirty: boolean } | null>(null);
  const cancelSpecimenAction = useRef<HTMLButtonElement>(null);
  const selected = draft?.specimens.find(item => item.id === selectedId);
  const actionSpecimen = specimenAction && draft?.specimens.find(item => item.id === specimenAction.id);
  const targetSpecimen = target ? draft?.specimens.find(item => item.id === target.specimenId) : undefined;
  const registered = Boolean(selected && canonicalCase?.specimens.some(specimen => specimen.id === selected.id));
  const writable = !persistent || Boolean(lease && !needsReload);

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
    if (!persistent || !id || !lease || view !== "reports") return;
    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const renewed = await renewLease(id, lease);
        if (active && leaseRef.current?.lease.lease_id === lease.lease_id) rememberLease(id, renewed);
      } catch {
        if (active && leaseRef.current?.lease.lease_id === lease.lease_id) {
          letGo();
          setError("Editing access was lost. Any unsaved changes are still in the editor.");
        }
      }
    }, Math.max(1000, Math.min(120000, new Date(lease.expires_at).getTime() - Date.now() - 30000)));
    return () => { active = false; window.clearTimeout(timer); };
  }, [draft?.reportId, lease, persistent, view]);

  useEffect(() => {
    function releaseOnExit() {
      const current = leaseRef.current;
      if (current) void releaseLease(current.id, current.lease).catch(() => {});
    }
    window.addEventListener("pagehide", releaseOnExit);
    return () => window.removeEventListener("pagehide", releaseOnExit);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.reportReadingSize = readingSize;
  }, [readingSize]);

  function changeReadingSize(value: string) {
    if (!isReadingSize(value)) return;
    setReadingSize(value);
    try { window.localStorage.setItem(readingSizeKey, value); }
    catch { /* Storage can be unavailable in the browser. */ }
  }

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

  function allowReplacement() {
    return !dirty || window.confirm(persistent ? "Discard changes that have not been saved to PostgreSQL?"
      : "Discard the current unsaved draft? It is only stored in this session.");
  }

  function openDraft(record: StoredReport) {
    const next = restoreDraft(record.draft);
    setRemoval(null);
    setDraft(next);
    setSelectedId(next.specimens[0]?.id ?? "");
    setRevision(record.revision);
    setDirty(false);
    setSavedNotice(false);
    setView("reports");
    setModal(null);
  }

  async function reviewSavedDraft() {
    if (!draft) return;
    const stored = await readDraft(draft.reportId);
    if (!stored) throw new Error("There is no saved working draft to review.");
    setSavedPreview(restoreDraft(stored.draft));
    setModal("savedPreview");
  }

  function applyPersistentDraft(record: PersistentDraft, keepSelection = true) {
    const next = restoreDraft(record.draft);
    savedDraftRef.current = next;
    setDraft(next);
    setSelectedId(id => keepSelection && next.specimens.some(item => item.id === id) ? id : next.specimens[0]?.id ?? "");
    setRevision(record.revision);
    setTemplateStates(record.templates);
    setRemoval(null);
    setDirty(false);
    setNeedsReload(false);
  }

  async function loadPersistentReport(id: string, caseId: string) {
    const info = await api<PersistentCase>(persistentPath(`/cases/${caseId}`));
    let record = await readDraft(id);
    let token: Lease | undefined;
    if (leaseRef.current?.id === id) token = leaseRef.current.lease;
    else {
      letGo();
      await releasePending.current;
      try { token = await acquireLease(id); }
      catch (cause) {
        if (!(cause instanceof ApiError && cause.status === 409 && record)) throw cause;
        setError(errorMessage(cause));
      }
    }
    try {
      if (token) record = await readDraft(id) ?? await post<PersistentDraft>(`${reportPath(id)}/draft`, { lease_id: token.lease_id });
      if (!record) throw new Error("The report has no saved draft to open.");
      if (token) rememberLease(id, token);
      setCanonicalCase(info);
      applyPersistentDraft(record, false);
      setUncertainCase(false);
      setReviewedCases(undefined);
      setSavedNotice(false);
      setModal(null);
      setView("reports");
    } catch (cause) {
      if (token) void releaseLease(id, token).catch(() => {});
      throw cause;
    }
  }

  async function refreshEditing(reload: boolean) {
    if (!draft || (reload && !allowReplacement())) return;
    const id = draft.reportId;
    if (reload) {
      await loadPersistentReport(id, draft.caseId);
      return;
    }
    await releasePending.current;
    const token = await acquireLease(id);
    try {
      const [record, info] = await Promise.all([
        readDraft(id), api<PersistentCase>(persistentPath(`/cases/${draft.caseId}`)),
      ]);
      const baseline = savedDraftRef.current;
      if (!record || record.revision !== revision || !baseline ||
        JSON.stringify(serializeDraft(baseline)) !== JSON.stringify(serializeDraft(restoreDraft(record.draft))) ||
        info.modified_at !== canonicalCase?.modified_at) {
        setNeedsReload(true);
        throw new Error("The saved draft has changed. Your unsaved text is still available for review.");
      }
      rememberLease(id, token);
      setNeedsReload(false);
    } catch (cause) {
      void releaseLease(id, token).catch(() => {});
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
    if (dirty && !keepWorkingCopy && !allowReplacement()) return;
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
    if (activeRequest.current || !allowReplacement()) return;
    void perform(async () => {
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
        await loadPersistentReport(registeredCase.report_id, registeredCase.id);
      } catch {
        setUncertainCase(true);
        setReviewedCases(undefined);
        throw new Error(`Case ${registeredCase.accession_number} was registered. Review the current cases to open its report.`);
      }
    });
  }

  function openExample() {
    if (!activeRequest.current && allowReplacement())
      void perform(async () => openDraft(await post<StoredReport>("/reports/example", {})));
  }

  function openPatient(id: string, confirmedMessage?: string) {
    setModal(null);
    void perform(async () => {
      const [record, linkedReports] = await Promise.all([
        persistent ? persistentPatient(id) : api<PatientRecord>(`/patients/${id}`),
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
      } else letGo();
      setPatient(record);
      setReports(linkedReports);
      setCaseOffset(linkedReports.length);
      setMoreCases(persistent && linkedReports.length === casePageSize);
      setView("patient");
    });
  }

  function openReport(id: string) {
    if (persistent) {
      if (draft?.reportId === id && dirty) { setView("reports"); return; }
      if (!activeRequest.current && allowReplacement()) void perform(async () => {
        const metadata = await api<{ case_id: string }>(reportPath(id));
        await loadPersistentReport(id, metadata.case_id);
      });
      return;
    }
    if (draft?.reportId === id) { setView("reports"); return; }
    if (!activeRequest.current && allowReplacement())
      void perform(async () => openDraft(await api<StoredReport>(`/reports/drafts/${id}`)));
  }

  function save() {
    if (!draft || revision === undefined) return;
    void perform(async () => {
      if (persistent) {
        applyPersistentDraft(await savePersistent(draft));
        setSavedNotice(true);
        return;
      }
      const stored = await put<StoredReport>(`/reports/drafts/${draft.reportId}`, { draft: serializeDraft(draft), revision });
      const canonical = restoreDraft(stored.draft);
      setDraft(current => current === draft ? canonical : current);
      setRevision(stored.revision);
      setRemoval(current => current && { ...current, dirty: true });
      setDirty(false);
      setSavedNotice(true);
    });
  }

  async function savePersistent(current: Draft) {
    if (!lease || revision === undefined || needsReload) throw new Error("Restore editing access before saving.");
    const body = { draft: serializeDraft(current), revision, lease_id: lease.lease_id };
    const path = `${reportPath(current.reportId)}/draft`;
    try { return await put<PersistentDraft>(path, body); }
    catch (cause) {
      if (!(cause instanceof ApiError) || (cause.detail as { code?: string })?.code !== "confirm_specimen_identity_change")
        throw cause;
      const changed = current.specimens.filter(item => {
        const previous = savedDraftRef.current?.specimens.find(specimen => specimen.id === item.id);
        return previous && specimenIdentityChanged(previous, item);
      });
      if (!changed.length || !window.confirm("The saved specimen context has changed. Keep the existing findings for clinical review?"))
        throw new Error("Save cancelled. Your changes remain in the editor.");
      return put<PersistentDraft>(path, { ...body, confirm_provisional_identity_changes: changed.map(item => item.id) });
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
      setNeedsReload(true);
      throw new Error("The change was saved. Reopen the report to refresh its canonical metadata.");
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
    if (!writable || activeRequest.current) return;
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

  function openNew() {
    if (storage === "checking" || storage === "unavailable") return;
    setError("");
    if (view === "patient" && patient) {
      setModal("new");
    }
    else { if (persistent) letGo(); setView("search"); }
  }

  function focusSpecimen(id: string) {
    requestAnimationFrame(() => document.getElementById(id ? `select-specimen-${id}` : "add-specimen")?.focus());
  }

  function confirmSpecimenAction() {
    if (!draft || !specimenAction || !actionSpecimen) return;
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

  return <>
    <header className="topbar"><div className="topbar-inner">
      <a className="brand" href="#workspace" aria-label="PathoDesk"><Logo decorative /></a>
      <nav aria-label="Main navigation">
        <a href="#workspace" aria-current={view === "reports" ? "page" : undefined} onClick={() => { if (!busy) { setError(""); setView("reports"); } }}><Icon name="file" size={16} /> Reports</a>
        <button type="button" disabled={busy} aria-current={view !== "reports" ? "page" : undefined}
          onClick={() => { if (storage !== "checking" && storage !== "unavailable") {
            if (persistent) letGo();
            setError(""); setView("search");
          } }}><Icon name="user" size={16} /> Patients</button>
        <button type="button" onClick={() => setModal("library")}><Icon name="template" size={16} /> Templates</button>
        <button type="button" onClick={() => setModal("settings")}>Settings</button>
      </nav>
      <button className="button primary nav-new" type="button" onClick={openNew} disabled={busy}><Icon name="plus" size={17} /> New report</button>
    </div></header>
    <main className="workspace" id="workspace">
      <div className="workspace-heading">
        <div><p className="breadcrumb">{view === "reports" ? <>Reports{draft &&
          <><Icon name="chevron" size={13} /> {draft.accession}</>}</> : <>Patients{view === "patient" && patient &&
          <><Icon name="chevron" size={13} /> {patientName(patient) || patient.laboratory_identifier}</>}</>}</p>
          <h1>{view === "search" ? "Patients" : view === "patient" && patient ? patientName(patient) || patient.laboratory_identifier
            : draft ? "Report editor" : "Reports"}</h1>
          {view === "reports" && draft && <p className="workspace-subtitle">{draft.example ? "Synthetic example" : `Accession ${draft.accession}`}</p>}
        </div>
        {view === "reports" && draft && <div className="workspace-actions"><span className="draft-label">Draft</span>
          {revision !== undefined && <button className="button secondary" onClick={save} disabled={busy || !dirty || !writable}>
            {persistent ? (busy && dirty ? "Saving…" : "Save draft") : "Save for this session"}</button>}
          <button className="button secondary" onClick={() => setModal("preview")}><Icon name="eye" size={17} /> Preview report</button>
          {persistent && <button className="button secondary" disabled={busy || !writable}
            onClick={() => setModal("discardDraft")}>Discard working draft</button>}
        </div>}
      </div>
      <div className="session-notice"><Icon name="info" size={17} />
        {persistent ? <p><strong>PostgreSQL storage.</strong> Confirmed saves persist across restarts. Use synthetic data only.</p>
          : storage === "temporary" ? <p><strong>Temporary session.</strong> Use synthetic data only. Patients and saved reports are lost when the backend restarts.</p>
          : <p>{storage === "checking" ? "Checking storage readiness…" : "Persistent storage is unavailable. Start PathoDesk with the Windows launcher, then retry."}
            {storage === "unavailable" && <button className="button secondary compact" onClick={() => setStorage("checking")}>Retry connection</button>}</p>}</div>
      {view === "search" && <PatientSearch persistent={persistent} select={openPatient} register={suggestion => {
        setRegistrationSuggestion(suggestion);
        setModal("register");
      }} />}
      {view === "patient" && patient && <PatientRecordView patient={patient} reports={reports} edit={() => setModal("editPatient")}
        create={openNew} open={openReport} back={() => setView("search")} busy={busy}
        loadMore={persistent && moreCases ? () => void perform(async () => {
          const page = await patientCases(patient.id, caseOffset);
          setReports(previous => [...previous, ...page.filter(item => !previous.some(existing => existing.id === item.id))]);
          setCaseOffset(caseOffset + page.length);
          setMoreCases(page.length === casePageSize);
        }) : undefined} />}
      {!modal && <ErrorText message={error} />}
      {view === "reports" && savedNotice && !dirty && <p role="status">{persistent ? "Draft saved to PostgreSQL." : "Saved for this session."}</p>}
      {persistent && view === "reports" && draft && <div className="workspace-actions">
        {dirty && <p role="status">Unsaved changes</p>}
        {!writable && <><p role="status">Read-only. Editing access is unavailable.</p>
          {!lease && !needsReload && <button className="button secondary" disabled={busy}
            onClick={() => void perform(() => refreshEditing(false))}>Retry editing</button>}
          <button className="button secondary" disabled={busy} onClick={() => void perform(reviewSavedDraft)}>Preview saved version</button>
          <button className="button secondary" disabled={busy} onClick={() => void perform(() => refreshEditing(true))}>Reopen saved draft</button>
        </>}
      </div>}
      {view === "reports" && !draft && <section className="panel welcome" aria-labelledby="welcome-title">
        <span className="welcome-icon section-icon"><Icon name="file" size={28} /></span>
        <h2 id="welcome-title">Start a pathology report</h2>
        <p>{persistent ? "Find a patient to open a registered report or register a new synthetic case."
          : "Create a draft for a synthetic case or open an example with two specimens."}</p>
        <div className="welcome-actions">
          <button className="button primary" onClick={openNew} disabled={busy || storage === "checking" || storage === "unavailable"}><Icon name="plus" size={16} /> New report</button>
          {storage === "temporary" && <button className="button secondary" onClick={openExample} disabled={busy}>Open synthetic example <Icon name="arrow" size={16} /></button>}
        </div>
      </section>}
      {view === "reports" && removal && <div className="specimen-undo">
        <p role="status">Specimen removed. Undo is available until the next draft edit.</p>
        <button type="button" className="button secondary" onClick={undoRemoval} disabled={!writable || busy}>Undo removal</button>
      </div>}
      {view === "reports" && draft && <div className="workspace-grid" inert={busy}>
        <Metadata draft={draft} selected={selected} select={setSelectedId} update={update} catalog={catalog}
          persistent={persistent} registered={registered} readOnly={!writable}
          correctCase={persistent ? () => { caseFormBase.current = canonicalCase; setModal("correctCase"); } : undefined}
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
          openPatient={revision === undefined ? undefined : () => openPatient(draft.patientId)} />
        <ReportEditor readOnly={!writable} draft={draft} selected={selected} update={update}
          acknowledgeDiagnosis={persistent ? () => void perform(() => mutatePersistent(access =>
            post<PersistentDraft>(`${reportPath(draft.reportId)}/draft/diagnosis-review/acknowledge`, access))) : undefined}
          onTemplate={section =>
          setTarget({ specimenId: selected?.id ?? "", section })} />
      </div>}
    </main>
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
      close={close} saved={id => openPatient(id, persistent
        ? modal === "register" ? "The patient was registered." : "The patient correction was saved."
        : undefined)} select={openPatient} persistent={persistent} />}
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
    {modal === "correctCase" && draft && canonicalCase && <Modal title="Correct case details" close={close} size="small-modal">
      <form onSubmit={event => {
        event.preventDefault();
        const values = Object.fromEntries([...new FormData(event.currentTarget).entries()].map(([key, value]) => [key, value || null]));
        if (caseFormBase.current) {
          for (const key of ["date_received", "requesting_service", "requesting_physician", "organization_id"] as const) {
            if ((values[key] ?? null) === (caseFormBase.current[key] ?? null)) values[key] = canonicalCase[key];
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
          <Field label="Requesting physician"><input name="requesting_physician" defaultValue={canonicalCase.requesting_physician ?? ""} /></Field>
          <ReferringOrganization current={canonicalCase.organization_id} />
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
            if (!window.confirm("Changing the specimen name may affect the applicability of its existing findings and templates. Keep the existing findings for review?"))
              throw new Error("Specimen correction cancelled.");
            return put<PersistentDraft>(path, { ...correction, ...access, confirm_identity_change: true });
          }
        })} />}
    {modal === "preview" && draft && <ReportPreview draft={draft} close={close} persistent={persistent} />}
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
          setView(patient?.id === draft.patientId ? "patient" : "search");
        })}>Discard working draft</button></footer>
    </Modal>}
    {modal === "library" && <TemplateLibrary close={close} />}
    {specimenAction && actionSpecimen && <Modal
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
    {modal === "settings" && <Modal title="Settings" close={close} size="small-modal">
      <div className="modal-scroll form-stack">
        <Field label="Report reading size"><select value={readingSize} onChange={event => changeReadingSize(event.target.value)}>
          <option value="compact">Compact</option>
          <option value="comfortable">Comfortable (default)</option>
          <option value="large">Large</option>
          <option value="extra-large">Extra large</option>
        </select></Field>
        <p className="fine-print">Applies to the on-screen report editor and preview.</p>
        <p className="reading-size-sample">I l 1 · O 0 · 1.25 mm</p>
      </div>
      <footer className="modal-footer"><button type="button" className="button secondary" onClick={close}>Done</button></footer>
    </Modal>}
    {target && draft && <TemplateDialog specimen={targetSpecimen} specimens={draft.specimens} section={target.section}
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
        setTarget(null);
      }} />}
  </>;
}
