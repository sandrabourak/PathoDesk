import { InlineFeedback, OperationStatus } from "./feedback";
import { useAccess } from "./access";
import { ReportStatusBadge } from "./ReportStatus";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, post, put } from "./api";
import type { SerializedReportDraft } from "./draftSerialization";
import { administrativeSexLabels, type AdministrativeSex, type Identifier } from "./report";
import { ErrorText, Field, Icon, Modal, RequiredLegend, focusInvalidField, useDecision } from "./ui";
import { invalidCalendarDate } from "./CalendarField";
import { PatientBirthDate } from "./PatientBirthDate";
import { LaboratorySearchInput, padLaboratorySequence, type LaboratorySearchValue } from "./LaboratorySearchInput";
import { patientRecord, persistentPath, persistentPatients, persistentPatient, uncertainWrite } from "./persistence";
import { automaticPatientName, calendarDate, displayPatientDate, patientFieldErrors, requiredDemographics,
  requiredKeys, todayCalendar, type RegistrationSuggestion, type RequiredDemographic } from "./patientRegistration";

const demographics = [
  ["street_address", "Street and house number"], ["address_line_2", "Additional address line"],
  ["postal_code", "Postal code"], ["city", "City"], ["region", "State, region or province"],
  ["country", "Country"], ["telephone", "Telephone"], ["email", "Email"],
] as const;
const contactGroups = [
  ["Address", demographics.slice(0, -2)],
  ["Telephone", [demographics[6]]],
  ["Email", [demographics[7]]],
] as const;
const patientNameFields = ["first_name", "middle_names", "last_name"] as const;
type PatientNameField = typeof patientNameFields[number];

export type PatientRecord = {
  id: string; laboratory_identifier: string; first_name: string; middle_names: string | null;
  last_name: string; birth_date: string; administrative_gender: AdministrativeSex | null;
  external_identifiers: Identifier[]; comments: string | null;
  revision: number; created_at: string; modified_at: string;
  demographic_exceptions?: Record<string, string>;
} & Record<typeof demographics[number][0], string | null>;

const duplicateReasons = {
  exact_names: "Matching names and date of birth.",
  first_name_one_edit: "Matching last name and date of birth. First name differs by one edit.",
  last_name_one_edit: "Matching first name and date of birth. Last name differs by one edit.",
  similar_names: "Similar names and matching date of birth.",
};
type DuplicateCandidate = Pick<PatientRecord, "id" | "first_name" | "last_name" | "birth_date"> &
  { match_reason?: keyof typeof duplicateReasons } &
  Partial<Pick<PatientRecord, "middle_names" | "laboratory_identifier" | "administrative_gender" | "external_identifiers">>;
type PatientSummary = {
  id: string; display_name: string; laboratory_identifier: string; birth_date: string;
  administrative_gender: AdministrativeSex | null; report_count?: number;
  external_identifiers?: Identifier[];
  match_reason?: keyof typeof duplicateReasons;
};

type IssuingAuthority = { system: string; name: string };

function useIssuingAuthorities() {
  const [authorities, setAuthorities] = useState<IssuingAuthority[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<IssuingAuthority[]>("/issuing-authorities", { signal: controller.signal }).then(setAuthorities, () => {
      if (!controller.signal.aborted) {
        setAuthorities([]);
        setFailed(true);
      }
    });
    return () => controller.abort();
  }, []);
  return { authorities, failed };
}

function authorityName(system: string, authorities: IssuingAuthority[] | null) {
  return authorities?.find(entry => entry.system === system)?.name ?? "Issuing authority unavailable";
}

function summary(patient: PatientRecord): PatientSummary {
  return { ...patient, display_name: patientName(patient) || patient.laboratory_identifier };
}

export type ReportSummary = {
  status?: string;
  assigned_pathologist_id?: string | null;
  assigned_pathologist_name?: string | null;
  id: string; case_id?: string; accession_number: string; report_date: string | null; created_at: string;
  specimen_names: string[]; reporting_pathologist: string;
};

export type StoredReport = { draft: SerializedReportDraft; revision: number; created_at: string; modified_at: string };

export function patientName(patient: PatientRecord): string {
  return [patient.first_name, patient.middle_names, patient.last_name].filter(part => part?.trim()).join(" ");
}

function displayDate(date: string): string {
  return date.slice(0, 10).split("-").reverse().join("/");
}

function PatientMatchesList({ patients, select, disabled, authorities = null, identifierQuery }: {
  patients: PatientSummary[]; select: (id: string) => void; disabled?: boolean;
  authorities?: IssuingAuthority[] | null; identifierQuery?: URLSearchParams;
}) {
  return <ul className="patient-results">{patients.map(patient => <li key={patient.id}>
    <button type="button" className="button secondary" disabled={disabled} onClick={() => select(patient.id)}>{patient.display_name}</button>
    <p>{patient.laboratory_identifier} · {displayPatientDate(patient.birth_date)}
      {patient.administrative_gender && ` · ${administrativeSexLabels[patient.administrative_gender]}`}
      {patient.report_count !== undefined && ` · ${patient.report_count} ${patient.report_count === 1 ? "report" : "reports"}`}</p>
    {identifierQuery && patient.external_identifiers?.filter(item => {
      const system = identifierQuery.get("namespace");
      const value = identifierQuery.get("identifier") ?? identifierQuery.get("q");
      if (system && item.system !== system) return false;
      if (!value) return Boolean(system);
      if (identifierQuery.get("exact")) return item.value === value;
      return identifierQuery.has("q") ? item.value.toLowerCase().includes(value.toLowerCase()) : item.value.includes(value);
    }).map(item => <p key={JSON.stringify([item.system, item.value])}>
      {authorityName(item.system, authorities)} · {item.value}</p>)}
  </li>)}</ul>;
}

export function PatientSearch({ select, register, persistent = false, active = true }: {
  select: (id: string) => void; register: (suggestion: RegistrationSuggestion) => void; persistent?: boolean; active?: boolean;
}) {
  const { can } = useAccess();
  const [submitted, setSubmitted] = useState({ query: new URLSearchParams(), offset: 0 });
  const [patients, setPatients] = useState<PatientSummary[] | null>(null);
  const [error, setError] = useState("");
  const { authorities } = useIssuingAuthorities();
  const [laboratory, setLaboratory] = useState<LaboratorySearchValue>({ sequence: "", checksum: "" });
  const [laboratoryError, setLaboratoryError] = useState("");
  const [birth, setBirth] = useState("");
  const [birthError, setBirthError] = useState("");
  const [externalOpen, setExternalOpen] = useState(false);
  const externalId = useId();
  const activeSearch = useRef<AbortController | null>(null);
  const today = todayCalendar(persistent);
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    activeSearch.current = controller;
    setPatients(null);
    setError("");
    const query = new URLSearchParams(submitted.query);
    query.set("offset", String(submitted.offset));
    const request = persistent
      ? persistentPatients(query, controller.signal).then(items => items.map(summary))
      : api<PatientSummary[]>(`/patients?${submitted.query}`, { signal: controller.signal });
    request
      .then(items => { if (!controller.signal.aborted) setPatients(items); })
      .catch(cause => {
        if (controller.signal.aborted) return;
        const message = errorMessage(cause);
        if (cause instanceof ApiError && cause.status === 403) {
          setError("You do not have permission to retrieve patient results.");
        } else if (message.startsWith("The running backend did not confirm the laboratory filter.")) {
          setError("The running backend did not confirm the laboratory filter. Check the connection and search again.");
        } else {
          setError("Check the connection and search again.");
        }
      });
    return () => controller.abort();
  }, [submitted, persistent, active]);

  return <section className="panel patient-panel" aria-label="Patient search">
    <form className="form-stack" onSubmit={event => {
      event.preventDefault();
      activeSearch.current?.abort();
      setPatients(null);
      setError("");
      const query = new URLSearchParams();
      for (const [key, value] of new FormData(event.currentTarget)) {
        if (key !== "birth_date" && String(value).trim()) query.set(key, String(value).trim());
      }
      if (persistent) {
        const date = calendarDate(birth);
        const invalidDate = birth && !date ? invalidCalendarDate
          : date && date > today ? "Date of birth cannot be in the future." : "";
        const invalidLaboratory = laboratory.malformed ? "Enter a valid laboratory patient number." : "";
        setBirthError(invalidDate);
        setLaboratoryError(invalidLaboratory);
        if (invalidDate || invalidLaboratory) return;
        if (date) query.set("birth_date", date);
        if (laboratory.sequence) {
          const padded = padLaboratorySequence(laboratory);
          setLaboratory(padded);
          query.set("laboratory_identifier", padded.sequence + (padded.checksum ? "-" + padded.checksum : ""));
        }
      }
      setSubmitted({ query, offset: 0 });
    }}>
      {persistent ? <>
        <div className="field-pair"><Field label="First name"><input name="given" /></Field>
          <Field label="Last name"><input name="family" /></Field></div>
        <PatientBirthDate value={birth} today={today} error={birthError}
          onChange={value => { setBirth(value); setBirthError(""); }} onInvalid={setBirthError} />
        <LaboratorySearchInput value={laboratory} error={laboratoryError} onChange={value => {
          setLaboratory(value);
          setLaboratoryError(value.malformed ? "Enter a valid laboratory patient number." : "");
        }} />
        <button type="button" className="patient-inline-action" aria-expanded={externalOpen} aria-controls={externalId}
          onClick={() => setExternalOpen(previous => !previous)}>
          <Icon name={externalOpen ? "minus" : "plus"} size={16} />Search external identifiers
        </button>
        <fieldset id={externalId} className="patient-fields" hidden={!externalOpen} disabled={!externalOpen}>
        <div className="field-pair"><Field label="External patient number"><input name="identifier" /></Field>
          <Field label="Issuing institution or system"><select name="namespace">
            <option value="">All issuing authorities</option>
            {authorities?.map(item => <option key={item.system} value={item.system}>{item.name}</option>)}
          </select></Field></div>
        <label><input type="checkbox" name="exact" value="true" /> Exact external number</label>
        </fieldset>
      </> : <Field label="Search patients"><input name="q" type="search" placeholder="Name, identifier or date of birth (YYYY-MM-DD)" /></Field>}
      <div className="workspace-actions"><button className="button primary">Search</button>
        {can("patient.register") && <button className="button secondary" type="button" onClick={event => {
          const form = event.currentTarget.form;
          if (!form) return;
          const current = new FormData(form);
          register(persistent ? { first_name: String(current.get("given") ?? "").trim() || undefined,
            last_name: String(current.get("family") ?? "").trim() || undefined }
            : { reference: String(current.get("q") ?? "").trim() || undefined });
        }}>Register new patient</button>}</div>
    </form>
    <ErrorText message={error} />
    {!patients && !error && !birthError && !laboratoryError && <p role="status">Searching patients…</p>}
    {patients?.length === 0 && !birthError && !laboratoryError && <p role="status">No matching patients.</p>}
    {patients && !birthError && !laboratoryError && <PatientMatchesList patients={patients} select={select} authorities={authorities}
      identifierQuery={submitted.query} />}
    {persistent && patients && !birthError && !laboratoryError && <div className="workspace-actions">
      {submitted.offset > 0 && <button className="button secondary" onClick={() =>
        setSubmitted({ ...submitted, offset: submitted.offset - 25 })}>Previous page</button>}
      {patients.length === 25 && <button className="button secondary" onClick={() =>
        setSubmitted({ ...submitted, offset: submitted.offset + 25 })}>Next page</button>}
    </div>}
  </section>;
}

export function PatientRecordView({ patient, reports, edit, create, open, assign, back, loadMore, busy }: {
  patient: PatientRecord; reports: ReportSummary[]; edit: () => void; create: () => void;
  open: (id: string) => void; assign?: (caseId: string) => void; back: () => void;
  loadMore?: () => void; busy?: boolean;
}) {
  const { can } = useAccess();
  const { authorities } = useIssuingAuthorities();
  const detail = [[ "Laboratory patient number", patient.laboratory_identifier ], ["Date of birth", displayPatientDate(patient.birth_date)],
    ["Sex (administrative)", patient.administrative_gender && administrativeSexLabels[patient.administrative_gender]],
    ...demographics.map(([key, label]) => [label, patient[key]]), ["Patient comments", patient.comments]];
  return <div className="form-stack">
    <section className="panel patient-panel" aria-label="Patient details">
      <div className="workspace-actions"><button type="button" className="button secondary" disabled={busy} onClick={back}>Back to patient search</button>
        {can("patient.correct") && <button type="button" className="button secondary" disabled={busy} onClick={edit}>Edit patient details</button>}
        {can("case.register") && <button type="button" className="button primary" disabled={busy} onClick={create}>{can("report.read") ? "Create new report" : "Register case"}</button>}</div>
      <dl className="patient-details">{detail.map(([label, value]) => value && <div key={label}>
        <dt>{label}</dt><dd>{value}</dd></div>)}
        {patient.external_identifiers.map(item => <div key={JSON.stringify([item.system, item.value])}>
          <dt>External patient number · {authorityName(item.system, authorities)}</dt><dd>{item.value}</dd></div>)}
      </dl>
    </section>
    <section className="panel patient-panel" aria-label="Pathology reports">
      <h2>Pathology reports</h2>
      {reports.length === 0 && <p>No reports for this patient.</p>}
      <ul className="patient-results">{reports.map(report => <li key={report.id}>
        <button type="button" className="button secondary" disabled={busy} onClick={() => open(report.id)}>{can("report.read") ? "Open report" : "Prepare case"} {report.accession_number}</button>
        <ReportStatusBadge status={report.status} />
        {report.assigned_pathologist_id !== undefined &&
          <span>{report.assigned_pathologist_id ? report.assigned_pathologist_name ?? "Assigned" : "Unassigned"}</span>}
        {assign && report.case_id && <button className="button secondary" disabled={busy}
          onClick={() => assign(report.case_id!)}>Case assignment</button>}
        <p>{displayDate(report.report_date ?? report.created_at)}
          {report.specimen_names.length > 0 && ` · ${report.specimen_names.join(", ")}`}
          {report.reporting_pathologist && ` · ${report.reporting_pathologist}`}</p>
      </li>)}</ul>
      {loadMore && <button className="button secondary" disabled={busy} onClick={loadMore}>Load more reports</button>}
    </section>
  </div>;
}

export function PatientForm({ patient, close, saved, select, persistent = false, suggestion, navigationGuard }: {
  patient?: PatientRecord; close: () => void; saved: (id: string) => void; select: (id: string) => void; persistent?: boolean;
  suggestion?: RegistrationSuggestion;
  navigationGuard?: { current: (() => Promise<boolean>) | null };
}) {
  const decide = useDecision();
  const [identifiers, setIdentifiers] = useState(() => (patient?.external_identifiers ?? [])
    .map(item => ({ ...item, key: crypto.randomUUID() })));
  const [dirty, setDirty] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [matches, setMatches] = useState<PatientSummary[]>([]);
  const [registeredId, setRegisteredId] = useState<string>();
  const [recovery, setRecovery] = useState<"registration" | "revision">();
  const [latest, setLatest] = useState(patient);
  const [review, setReview] = useState<{ record?: PatientRecord; matches?: PatientRecord[] }>();
  const [attempt, setAttempt] = useState<URLSearchParams>();
  const requestId = useRef(crypto.randomUUID());
  const submitting = useRef(false);
  const registrationForm = useRef<HTMLFormElement>(null);
  const returnToRegistration = useRef<HTMLButtonElement>(null);
  const [values, setValues] = useState({
    first_name: patient?.first_name ?? suggestion?.first_name ?? "",
    last_name: patient?.last_name ?? suggestion?.last_name ?? "",
    middle_names: patient?.middle_names ?? "",
    birth_date: displayPatientDate(patient?.birth_date ?? ""),
  });
  const [contacts, setContacts] = useState(() => Object.fromEntries(
    demographics.map(([key]) => [key, patient?.[key] ?? ""]),
  ));
  const [expandedContacts, setExpandedContacts] = useState<Record<string, boolean>>({});
  const { authorities, failed: authorityLoadFailed } = useIssuingAuthorities();
  const [showAuthorityHelp, setShowAuthorityHelp] = useState(false);
  const automaticNames = useRef<Partial<Record<PatientNameField, string>>>({});
  const [reasons, setReasons] = useState(patient?.demographic_exceptions ?? {});
  const [searchNameReview, setSearchNameReview] = useState<Partial<Record<"first_name" | "last_name", "pending" | "confirmed">>>({
    first_name: !patient && suggestion?.first_name ? "pending" : undefined,
    last_name: !patient && suggestion?.last_name ? "pending" : undefined,
  });
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [showReasons, setShowReasons] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const reasonPrefix = useId();
  const contactPrefix = useId();
  const today = todayCalendar(persistent);
  const missing = requiredKeys.filter(key => !values[key].trim());

  function editValue(key: keyof typeof values, value: string) {
    setValues(previous => ({ ...previous, [key]: value }));
    setFieldErrors(previous => ({ ...previous, [key]: "" }));
    if (key !== "middle_names" && value.trim()) setReasons(previous => ({ ...previous, [key]: "" }));
    changed();
  }

  function normalizeName(key: PatientNameField) {
    const raw = values[key];
    const capitalized = automaticPatientName(raw, automaticNames.current[key], patient?.[key]);
    if (!capitalized) return raw;
    automaticNames.current[key] = raw;
    editValue(key, capitalized);
    return capitalized;
  }

  function focusReason(key: RequiredDemographic) {
    setShowReasons(true);
    requestAnimationFrame(() => document.getElementById(reasonPrefix + key)?.focus());
  }

  function changed() {
    setDirty(true);
    setMatches([]);
    setError("");
    setRegisteredId(undefined);
  }

  async function canLeave() {
    if (recovery === "registration") {
      setError("Retrieve and review the current patient records before leaving registration.");
      return false;
    }
    return !pending && (!dirty || await decide({
      title: "Discard unsaved patient details",
      message: "The patient form contains changes that have not been saved.",
      actions: [{ label: "Discard changes", value: "discard", destructive: true }],
    }) === "discard");
  }
  useEffect(() => {
    if (!navigationGuard) return;
    navigationGuard.current = canLeave;
    return () => { navigationGuard.current = null; };
  });
  async function cancel() { if (await canLeave()) close(); }

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) { event.preventDefault(); event.returnValue = ""; }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!patient && matches.length) return;
    void submitPatient(event.currentTarget);
  }

  async function submitPatient(form: HTMLFormElement, confirmedMatches: string[] = []) {
    if (submitting.current || recovery) return;
    setMatches([]);
    const submitted = Object.fromEntries(new FormData(form));
    const invalid: Record<string, string> = {};
    for (const key of patientNameFields) submitted[key] = normalizeName(key);
    for (const key of requiredKeys) {
      if (!values[key].trim() && (!persistent || !reasons[key]?.trim())) {
        invalid[key] = persistent ? "Enter " + requiredDemographics[key] + " or supply a reason."
          : requiredDemographics[key] + " is required.";
        if (persistent) {
          invalid["reason_" + key] = "Enter a reason for missing " + requiredDemographics[key] + ".";
          setShowReasons(true);
        }
      }
    }
    const birth = calendarDate(values.birth_date);
    if (values.birth_date.trim() && !birth) invalid.birth_date = invalidCalendarDate;
    else if (birth && birth > today) invalid.birth_date = "Date of birth cannot be in the future.";
    for (const key of ["first_name", "last_name"] as const) {
      if (searchNameReview[key] === "pending" && String(submitted[key]).trim())
        invalid[key] = "Confirm " + requiredDemographics[key] + " before registering.";
    }
    identifiers.forEach(({ system, value }, index) => {
      if (!system.trim()) invalid[`identifier_${index}_system`] = "Select the issuing institution or system.";
      if (!value.trim()) invalid[`identifier_${index}_value`] = "Enter the external patient number.";
    });
    const email = form.querySelector<HTMLInputElement>('input[name="email"]');
    if (email?.validity.typeMismatch) invalid.email = "Enter a valid Email.";
    setAttempted(true);
    setFieldErrors(invalid);
    setError("");
    if (Object.keys(invalid).length) { focusInvalidField(form); return; }
    submitted.birth_date = birth ?? "";
    for (const key of requiredKeys) {
      if (persistent && reasons[key] && missing.includes(key)) submitted["reason_" + key] = reasons[key];
    }
    const payload = {
      ...submitted, middle_names: submitted.middle_names || null, administrative_gender: submitted.administrative_gender || null,
      comments: submitted.comments || null, external_identifiers: identifiers.map(({ system, value }) => ({ system, value })),
      confirmed_matches: confirmedMatches,
      ...Object.fromEntries(demographics.map(([key]) => [key, String(submitted[key] ?? "").trim() ? submitted[key] : null])),
    };
    const addedIndexes = payload.external_identifiers.flatMap((item, index) =>
      latest?.external_identifiers.some(existing => existing.system === item.system && existing.value === item.value) ? [] : [index]);
    submitting.current = true;
    setPending(true);
    setError("");
    try {
      const record = persistent ? await savePersistentPatient() : patient
        ? await put<PatientRecord>(`/patients/${patient.id}`, { ...payload, revision: patient.revision })
        : await post<PatientRecord>("/patients", { ...payload, request_id: requestId.current });
      saved(record.id);
    } catch (cause) {
      const detail = cause instanceof ApiError ? cause.detail as {
        code?: string; patient_id?: string; matches?: (PatientSummary | DuplicateCandidate)[];
      } : null;
      if (detail?.code === "potential_duplicates" && detail.matches) setMatches(detail.matches.map(match =>
        "display_name" in match ? match : { id: match.id, birth_date: match.birth_date,
          display_name: [match.first_name, match.middle_names, match.last_name].filter(Boolean).join(" "),
          laboratory_identifier: match.laboratory_identifier ?? "",
          administrative_gender: match.administrative_gender ?? null,
          external_identifiers: match.external_identifiers, match_reason: match.match_reason }));
      else if (detail?.code === "identifier_already_registered" && detail.patient_id) {
        setRegisteredId(detail.patient_id);
        setError("This identifier already belongs to a registered patient.");
      }
      else if (detail?.code === "issuing_authorities_unavailable") setError(errorMessage(cause));
      else if (persistent && !patient && uncertainWrite(cause)) {
        const query = new URLSearchParams();
        const identifier = identifiers[0];
        if (identifier) {
          query.set("identifier", identifier.value);
          query.set("namespace", identifier.system);
          query.set("exact", "true");
        } else {
          for (const [field, parameter] of [["first_name", "given"], ["last_name", "family"], ["birth_date", "birth_date"]]) {
            if (submitted[field]) query.set(parameter, String(submitted[field]));
          }
        }
        setAttempt(query);
        setRecovery("registration");
        setReview(undefined);
        setError("Registration may already have succeeded. Check the current patient records before another attempt.");
      } else if (persistent && detail?.code === "stale_patient_revision") {
        setRecovery("revision");
        setReview(undefined);
        setError("Another session changed this patient record. Your corrections are still in this form.");
      } else {
        const validation = patientFieldErrors(cause, Object.fromEntries(demographics), addedIndexes);
        if (validation) {
          setFieldErrors(validation.fields);
          if (validation.form) setError("Check the entered patient details and try again.");
        } else setError(errorMessage(cause));
      }
    } finally {
      submitting.current = false;
      setPending(false);
    }

    async function savePersistentPatient() {
      const { external_identifiers, ...fields } = payload;
      const details: Record<string, unknown> = fields;
      const demographic_exceptions: Record<string, string> = {};
      for (const key of ["first_name", "last_name", "birth_date"] as const) {
        const reason = String(submitted[`reason_${key}`] ?? "").trim();
        if (!String(submitted[key] ?? "").trim() && reason) demographic_exceptions[key] = reason;
        delete details[`reason_${key}`];
        details[key] = String(submitted[key] ?? "").trim() ? submitted[key] : null;
      }
      const body = { ...details, demographic_exceptions };
      if (!patient) return patientRecord(await post<Parameters<typeof patientRecord>[0]>(persistentPath("/patients"),
        { ...body, external_identifiers }));
      if (latest && latest !== patient) {
        for (const key of ["first_name", "middle_names", "last_name", "birth_date", "administrative_gender",
          "comments", ...demographics.map(([name]) => name)] as const) {
          if (String(submitted[key] ?? "") === (patient[key] ?? "")) details[key] = latest[key] || null;
        }
        for (const key of ["first_name", "last_name", "birth_date"] as const) {
          if (String(submitted[key] ?? "") !== (patient[key] ?? "") ||
            String(submitted[`reason_${key}`] ?? "") !== (patient.demographic_exceptions?.[key] ?? "")) continue;
          delete demographic_exceptions[key];
          const reason = latest.demographic_exceptions?.[key];
          if (reason) demographic_exceptions[key] = reason;
        }
        Object.assign(body, details);
      }
      return patientRecord(await api<Parameters<typeof patientRecord>[0]>(persistentPath(`/patients/${patient.id}`), {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, revision: latest?.revision,
          add_identifiers: addedIndexes.map(index => external_identifiers[index]) }),
      }));
    }
  }

  async function retrieveReview() {
    if (submitting.current) return;
    submitting.current = true;
    setPending(true);
    try {
      if (patient) setReview({ record: await persistentPatient(patient.id) });
      else if (attempt) setReview({ matches: await persistentPatients(attempt, new AbortController().signal) });
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      submitting.current = false;
      setPending(false);
    }
  }

  function identifierChange(key: string, field: keyof Identifier, value: string) {
    setIdentifiers(previous => previous.map(item => item.key === key ? { ...item, [field]: value } : item));
    setFieldErrors(previous => ({ ...previous, [`identifier_${identifiers.findIndex(item => item.key === key)}_${field}`]: "" }));
    changed();
  }

  function nameField(key: PatientNameField, label: string) {
    const review = key === "middle_names" ? undefined : searchNameReview[key];
    const confirmed = review === "confirmed";
    return <div className="patient-name">
      <Field label={label} required={key !== "middle_names"} error={fieldErrors[key]}
        action={review && <button className="icon-button patient-search-confirm" type="button" disabled={!values[key].trim()}
          title={confirmed ? "Confirmed" : "Suggested from search. Review and confirm."}
          aria-label={`Confirm ${label}`} aria-pressed={Boolean(confirmed)} onClick={() => {
            normalizeName(key);
            setSearchNameReview(previous => ({ ...previous, [key]: "confirmed" }));
            setFieldErrors(previous => ({ ...previous, [key]: "" }));
          }}><Icon name="check" size={16} /></button>}>
        <input name={key} required={key !== "middle_names" && !persistent} value={values[key]}
          onChange={event => {
            if (review) setSearchNameReview(previous => ({ ...previous, [key]: undefined }));
            editValue(key, event.target.value);
          }} onBlur={() => normalizeName(key)} />
      </Field>
      {key !== "middle_names" && reasonLink(key)}
    </div>;
  }

  function reasonLink(key: RequiredDemographic) {
    return persistent && missing.includes(key) && (attempted || showReasons) && !reasons[key]?.trim()
      ? <button className="button secondary compact" type="button" onClick={() => focusReason(key)}>
        Add reason for missing {requiredDemographics[key]}
      </button> : null;
  }

  async function confirmDistinct() {
    if (patient || await decide({
      title: "Register a different patient",
      message: "Confirm that the matching records belong to different patients.",
      actions: [{ label: "Confirm registration", value: "confirm" }],
    }) === "confirm") {
      if (registrationForm.current) void submitPatient(registrationForm.current, matches.map(match => match.id));
    }
  }

  return <><Modal title={patient ? "Edit patient details" : "Register patient"} close={cancel} size="preview-modal patient-modal" width="medium">
    <form ref={registrationForm} onSubmit={submit} onChange={event => {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLSelectElement) {
        const { name } = event.target;
        if (name && !Object.hasOwn(values, name)) setFieldErrors(previous => ({ ...previous, [name]: "" }));
      }
      changed();
    }} noValidate>
      <div className="modal-scroll form-stack">
        <fieldset disabled={pending} className="patient-fields form-stack">
          <legend>Patient identity</legend>
          <RequiredLegend>{persistent ? "Required unless a reason for missing information is provided." : "Required fields"}</RequiredLegend>
          {suggestion?.reference && <p className="fine-print">Search reference {suggestion.reference}</p>}
          {nameField("first_name", "First name")}
          {nameField("middle_names", "Middle names")}
          {nameField("last_name", "Last name")}
          <PatientBirthDate required nativeRequired={!persistent} value={values.birth_date} today={today}
            error={fieldErrors.birth_date} onChange={value => editValue("birth_date", value)}
            onInvalid={error => setFieldErrors(previous => ({ ...previous, birth_date: error }))} />
          {reasonLink("birth_date")}
          <Field label="Sex (administrative)" error={fieldErrors.administrative_gender}><select name="administrative_gender" defaultValue={patient?.administrative_gender ?? ""}>
            <option value="">Unspecified</option>
            {Object.entries(administrativeSexLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select></Field>
        </fieldset>
        <fieldset className="patient-fields patient-optional form-stack" disabled={pending} aria-label="External identifiers">
          {identifiers.map((item, index) => {
            const permanent = Boolean(patient && index < patient.external_identifiers.length);
            return <div className="form-stack" key={item.key}>
              {permanent ? <p>{authorityName(item.system, authorities)}</p> :
                <Field label={`Issuing institution or system ${index + 1}`} required error={fieldErrors[`identifier_${index}_system`]}>
                  <select required value={item.system} onChange={event => identifierChange(item.key, "system", event.target.value)}>
                    <option value="">Select an issuing authority</option>
                    {authorities?.map(entry => <option key={entry.system} value={entry.system}>{entry.name}</option>)}
                  </select>
                </Field>}
              <Field label={`External patient number ${index + 1}`} required={!permanent} error={fieldErrors[`identifier_${index}_value`]}>
                <input required={!permanent} readOnly={permanent} value={item.value}
                  onChange={event => identifierChange(item.key, "value", event.target.value)} />
              </Field>
              {!permanent && <button type="button" className="patient-inline-action" onClick={() => {
                setIdentifiers(previous => previous.filter(entry => entry.key !== item.key)); changed();
              }}>Remove external identifier {index + 1}</button>}
            </div>;
          })}
          <button type="button" className="patient-inline-action" disabled={authorities === null} onClick={() => {
            if (!authorities?.length) { setShowAuthorityHelp(true); return; }
            setIdentifiers(previous => [...previous, { key: crypto.randomUUID(), system: "", value: "" }]);
          }}><Icon name="plus" size={16} />Add external identifier</button>
          {showAuthorityHelp && <p className="fine-print" role="status">{authorityLoadFailed
            ? "The issuing authority directory is unavailable. You can continue without an external identifier."
            : "Configure an issuing authority before adding an external identifier. You can continue without one."}</p>}
        </fieldset>
        <div className="patient-optional">
          {contactGroups.map(([group, fields]) => {
            const expanded = Boolean(expandedContacts[group] || fields.some(([key]) => fieldErrors[key]));
            const populated = fields.some(([key]) => contacts[key].trim());
            const id = contactPrefix + group;
            return <div className="patient-contact" key={group}>
              <button type="button" className="patient-inline-action" aria-expanded={expanded} aria-controls={id}
                onClick={() => setExpandedContacts(previous => ({ ...previous, [group]: !expanded }))}>
                <Icon name={expanded ? "minus" : "plus"} size={16} />{group}{populated && <small>Provided</small>}
              </button>
              <fieldset id={id} className="patient-fields patient-contact-fields" hidden={!expanded}
                disabled={pending} aria-label={group}>
              {fields.map(([key, label]) => <Field label={label} key={key} error={fieldErrors[key]}><input name={key}
              type={key === "email" ? "email" : key === "telephone" ? "tel" : "text"}
              value={contacts[key]} onChange={event => setContacts(previous => ({ ...previous, [key]: event.target.value }))} /></Field>)}
              </fieldset>
            </div>;
          })}
        </div>
        <Field label="Patient comments" error={fieldErrors.comments}><textarea name="comments" disabled={pending} rows={3} defaultValue={patient?.comments ?? ""} /></Field>
        <ErrorText message={error} />
        {recovery && <section className="form-stack" aria-label="Review current patient records">
          <button type="button" className="button secondary" disabled={pending} onClick={() => void retrieveReview()}>
            Retrieve current patient records
          </button>
          {review?.matches && (review.matches.length
            ? <PatientMatchesList patients={review.matches.map(summary)} select={select} disabled={pending} />
            : <p>No matching patient was found using the submitted details.</p>)}
          {review?.record && latest && <dl className="patient-details">
            {([["first_name", "First name"], ["middle_names", "Middle names"], ["last_name", "Last name"],
              ["birth_date", "Date of birth"], ["administrative_gender", "Sex"], ...demographics,
              ["comments", "Patient comments"]] as const).filter(([key]) => latest[key] !== review.record?.[key])
              .map(([key, label]) => <div key={key}><dt>{label}</dt>
                <dd>Previously {latest[key] || "blank"} · Current {review.record?.[key] || "blank"}</dd></div>)}
            {review.record.external_identifiers.map(item => <div key={JSON.stringify(item)}>
              <dt>{authorityName(item.system, authorities)}</dt><dd>{item.value}</dd></div>)}
          </dl>}
          {review && <button type="button" className="button secondary" disabled={pending} onClick={() => {
            if (review.record) setLatest(review.record);
            setRecovery(undefined);
            setReview(undefined);
            setError("");
          }}>{review.record ? "Keep my corrections after review" : "I reviewed the results and need another registration attempt"}</button>}
        </section>}
        {registeredId && <button type="button" className="button secondary" onClick={() => select(registeredId)}>
          Open existing patient record
        </button>}
        {patient && matches.length > 0 && <section className="form-stack" aria-label="Potential duplicates">
          <p role="alert">Potential duplicate. Review the matching records before proceeding.</p>
          <PatientMatchesList patients={matches} select={select} disabled={pending} />
        </section>}
        {persistent && missing.length > 0 && <details className="patient-optional" open={showReasons} onToggle={event => setShowReasons(event.currentTarget.open)}>
          <summary>Reasons for missing demographics</summary>
          <fieldset disabled={pending} className="patient-fields form-stack">
            {missing.map(key => <Field key={key} fieldId={reasonPrefix + key} required
              label={`Reason for missing ${requiredDemographics[key]}`} error={fieldErrors["reason_" + key]}>
              <input value={reasons[key] ?? ""} required onChange={event => {
                setReasons(previous => ({ ...previous, [key]: event.target.value }));
                setFieldErrors(previous => ({ ...previous, [key]: "", ["reason_" + key]: "" }));
              }} />
            </Field>)}
          </fieldset>
        </details>}
      </div>
      <footer className="modal-footer">
        <button type="button" className="button secondary" onClick={cancel} disabled={pending}>Cancel</button>
        <button className="button primary" disabled={pending || Boolean(recovery)}>{patient ? "Save patient details" : "Register patient"}</button>
        {patient && matches.length > 0 && <button type="button" className="button secondary" onClick={confirmDistinct} disabled={pending}>
          Confirm this is a different person
        </button>}
      </footer>
    </form>
  </Modal>
  {!patient && matches.length > 0 && <Modal title="Potential duplicate patient" size="duplicate-review"
    initialFocus={returnToRegistration} close={() => setMatches([])}>
    <div className="modal-scroll form-stack">
      <p className="duplicate-warning"><Icon name="info" />
        A patient with similar information already exists. Please review the existing record before registering a new patient.
      </p>
      <section>
        <h3>Entered patient details</h3>
        <p>{[values.first_name, values.middle_names, values.last_name].filter(Boolean).join(" ")} · {values.birth_date}</p>
      </section>
      <h3>{matches.length === 1 ? "Existing patient record" : "Existing patient records"}</h3>
      {matches.map(match => <section key={match.id} className="duplicate-candidate form-stack">
        <h3>{match.display_name}</h3>
        <dl className="patient-details">
          <div><dt>Laboratory patient number</dt><dd id={contactPrefix + match.id}>{match.laboratory_identifier || "Unavailable"}</dd></div>
          <div><dt>Date of birth</dt><dd>{displayPatientDate(match.birth_date)}</dd></div>
          {match.administrative_gender && <div><dt>Administrative sex</dt><dd>{administrativeSexLabels[match.administrative_gender]}</dd></div>}
          {match.external_identifiers?.map(item => <div key={JSON.stringify([item.system, item.value])}>
            <dt>{authorityName(item.system, authorities)}</dt><dd>{item.value}</dd>
          </div>)}
        </dl>
        <p>{match.match_reason ? duplicateReasons[match.match_reason] : "Potential demographic match."}</p>
        <button type="button" className="button secondary" aria-describedby={contactPrefix + match.id}
          onClick={() => select(match.id)}>Open existing patient record</button>
      </section>)}
    </div>
    <footer className="modal-footer">
      <button ref={returnToRegistration} type="button" className="button secondary" onClick={() => setMatches([])}>Return to registration</button>
      <button type="button" className="button secondary" onClick={confirmDistinct}>Register as a different patient</button>
    </footer>
  </Modal>}</>;
}
