import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, errorMessage, post, put } from "./api";
import type { SerializedReportDraft } from "./draftSerialization";
import { administrativeSexLabels, type AdministrativeSex, type Identifier } from "./report";
import { ErrorText, Field, Modal } from "./ui";
import { patientRecord, persistentPath, persistentPatients, persistentPatient, uncertainWrite } from "./persistence";

const demographics = [
  ["street_address", "Street address"], ["address_line_2", "Additional address line"],
  ["postal_code", "Postal code"], ["city", "City"], ["region", "State, region or province"],
  ["country", "Country"], ["telephone", "Telephone"], ["email", "Email"],
] as const;

export type PatientRecord = {
  id: string; laboratory_identifier: string; first_name: string; middle_names: string | null;
  last_name: string; birth_date: string; administrative_gender: AdministrativeSex | null;
  external_identifiers: Identifier[]; comments: string | null;
  revision: number; created_at: string; modified_at: string;
  demographic_exceptions?: Record<string, string>;
} & Record<typeof demographics[number][0], string | null>;

type DuplicateCandidate = { id: string; first_name: string; last_name: string; birth_date: string };
type PatientSummary = {
  id: string; display_name: string; laboratory_identifier: string; birth_date: string;
  administrative_gender: AdministrativeSex | null; report_count?: number;
};

function summary(patient: PatientRecord): PatientSummary {
  return { ...patient, display_name: patientName(patient) || patient.laboratory_identifier };
}

export type ReportSummary = {
  id: string; accession_number: string; report_date: string | null; created_at: string;
  specimen_names: string[]; reporting_pathologist: string;
};

export type StoredReport = { draft: SerializedReportDraft; revision: number; created_at: string; modified_at: string };

export function patientName(patient: PatientRecord): string {
  return [patient.first_name, patient.middle_names, patient.last_name].filter(part => part?.trim()).join(" ");
}

function displayDate(date: string): string {
  return date.slice(0, 10).split("-").reverse().join("/");
}

function PatientMatchesList({ patients, select, disabled }: {
  patients: PatientSummary[]; select: (id: string) => void; disabled?: boolean;
}) {
  return <ul className="patient-results">{patients.map(patient => <li key={patient.id}>
    <button type="button" className="button secondary" disabled={disabled} onClick={() => select(patient.id)}>{patient.display_name}</button>
    <p>{patient.laboratory_identifier} · {displayDate(patient.birth_date)}
      {patient.administrative_gender && ` · ${administrativeSexLabels[patient.administrative_gender]}`}
      {patient.report_count !== undefined && ` · ${patient.report_count} ${patient.report_count === 1 ? "report" : "reports"}`}</p>
  </li>)}</ul>;
}

export function PatientSearch({ select, register, persistent = false }: {
  select: (id: string) => void; register: () => void; persistent?: boolean;
}) {
  const [submitted, setSubmitted] = useState({ query: new URLSearchParams(), offset: 0 });
  const [patients, setPatients] = useState<PatientSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setPatients(null);
    setError("");
    const query = new URLSearchParams(submitted.query);
    query.set("offset", String(submitted.offset));
    const request = persistent
      ? persistentPatients(query, controller.signal).then(items => items.map(summary))
      : api<PatientSummary[]>(`/patients?${submitted.query}`, { signal: controller.signal });
    request
      .then(items => { if (!controller.signal.aborted) setPatients(items); })
      .catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); });
    return () => controller.abort();
  }, [submitted, persistent]);

  return <section className="panel patient-panel" aria-label="Patient search">
    <form className="form-stack" onSubmit={event => {
      event.preventDefault();
      const query = new URLSearchParams();
      for (const [key, value] of new FormData(event.currentTarget)) {
        if (String(value).trim()) query.set(key, String(value).trim());
      }
      setSubmitted({ query, offset: 0 });
    }}>
      {persistent ? <>
        <div className="field-pair"><Field label="First name"><input name="given" /></Field>
          <Field label="Last name"><input name="family" /></Field></div>
        <Field label="Date of birth"><input type="date" name="birth_date" /></Field>
        <div className="field-pair"><Field label="Patient identifier"><input name="identifier" /></Field>
          <Field label="Identifier namespace"><input name="namespace" /></Field></div>
        <label><input type="checkbox" name="exact" value="true" /> Exact identifier</label>
      </> : <Field label="Search patients"><input name="q" type="search" placeholder="Name, identifier or date of birth (YYYY-MM-DD)" /></Field>}
      <div className="workspace-actions"><button className="button primary">Search</button>
        <button className="button secondary" type="button" onClick={register}>Register new patient</button></div>
    </form>
    <ErrorText message={error} />
    {!patients && !error && <p role="status">Searching patients…</p>}
    {patients?.length === 0 && <p role="status">No matching patients.</p>}
    {patients && <PatientMatchesList patients={patients} select={select} />}
    {persistent && patients && <div className="workspace-actions">
      {submitted.offset > 0 && <button className="button secondary" onClick={() =>
        setSubmitted({ ...submitted, offset: submitted.offset - 25 })}>Previous page</button>}
      {patients.length === 25 && <button className="button secondary" onClick={() =>
        setSubmitted({ ...submitted, offset: submitted.offset + 25 })}>Next page</button>}
    </div>}
  </section>;
}

export function PatientRecordView({ patient, reports, edit, create, open, back, loadMore, busy }: {
  patient: PatientRecord; reports: ReportSummary[]; edit: () => void; create: () => void;
  open: (id: string) => void; back: () => void;
  loadMore?: () => void; busy?: boolean;
}) {
  const detail = [[ "Patient identifier", patient.laboratory_identifier ], ["Date of birth", displayDate(patient.birth_date)],
    ["Sex (administrative)", patient.administrative_gender && administrativeSexLabels[patient.administrative_gender]],
    ...demographics.map(([key, label]) => [label, patient[key]]), ["Patient comments", patient.comments]];
  return <div className="form-stack">
    <section className="panel patient-panel" aria-label="Patient details">
      <div className="workspace-actions"><button type="button" className="button secondary" disabled={busy} onClick={back}>Back to patient search</button>
        <button type="button" className="button secondary" disabled={busy} onClick={edit}>Edit patient details</button>
        <button type="button" className="button primary" disabled={busy} onClick={create}>Create new report</button></div>
      <dl className="patient-details">{detail.map(([label, value]) => value && <div key={label}>
        <dt>{label}</dt><dd>{value}</dd></div>)}
        {patient.external_identifiers.map(item => <div key={JSON.stringify([item.system, item.value])}>
          <dt>External identifier · {item.system}</dt><dd>{item.value}</dd></div>)}
      </dl>
    </section>
    <section className="panel patient-panel" aria-label="Pathology reports">
      <h2>Pathology reports</h2>
      {reports.length === 0 && <p>No reports for this patient.</p>}
      <ul className="patient-results">{reports.map(report => <li key={report.id}>
        <button type="button" className="button secondary" disabled={busy} onClick={() => open(report.id)}>Open report {report.accession_number}</button>
        <p>{displayDate(report.report_date ?? report.created_at)}
          {report.specimen_names.length > 0 && ` · ${report.specimen_names.join(", ")}`}
          {report.reporting_pathologist && ` · ${report.reporting_pathologist}`}</p>
      </li>)}</ul>
      {loadMore && <button className="button secondary" disabled={busy} onClick={loadMore}>Load more reports</button>}
    </section>
  </div>;
}

export function PatientForm({ patient, close, saved, select, persistent = false }: {
  patient?: PatientRecord; close: () => void; saved: (id: string) => void; select: (id: string) => void; persistent?: boolean;
}) {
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

  function changed() {
    setDirty(true);
    setMatches([]);
    setError("");
    setRegisteredId(undefined);
  }

  function cancel() {
    if (recovery === "registration") {
      setError("Retrieve and review the current patient records before leaving registration.");
      return;
    }
    if (!pending && (!dirty || window.confirm("Discard unsaved patient details?"))) close();
  }

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) { event.preventDefault(); event.returnValue = ""; }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current || recovery) return;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    const confirming = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "distinct";
    const payload = {
      ...values, middle_names: values.middle_names || null, administrative_gender: values.administrative_gender || null,
      comments: values.comments || null, external_identifiers: identifiers.map(({ system, value }) => ({ system, value })),
      confirmed_matches: confirming ? matches.map(match => match.id) : [],
      ...Object.fromEntries(demographics.map(([key]) => [key, String(values[key] ?? "").trim() ? values[key] : null])),
    };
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
          display_name: [match.first_name, match.last_name].filter(Boolean).join(" "),
          laboratory_identifier: "", administrative_gender: null }));
      else if (detail?.code === "identifier_already_registered" && detail.patient_id) {
        setRegisteredId(detail.patient_id);
        setError("This identifier already belongs to a registered patient.");
      }
      else if (persistent && !patient && uncertainWrite(cause)) {
        const query = new URLSearchParams();
        const identifier = identifiers[0];
        if (identifier) {
          query.set("identifier", identifier.value);
          query.set("namespace", identifier.system);
          query.set("exact", "true");
        } else {
          for (const [field, parameter] of [["first_name", "given"], ["last_name", "family"], ["birth_date", "birth_date"]]) {
            if (values[field]) query.set(parameter, String(values[field]));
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
      } else setError(errorMessage(cause));
    } finally {
      submitting.current = false;
      setPending(false);
    }

    async function savePersistentPatient() {
      const { external_identifiers, ...fields } = payload;
      const details: Record<string, unknown> = fields;
      const demographic_exceptions: Record<string, string> = {};
      for (const key of ["first_name", "last_name", "birth_date"] as const) {
        const reason = String(values[`reason_${key}`] ?? "").trim();
        if (!String(values[key] ?? "").trim() && reason) demographic_exceptions[key] = reason;
        delete details[`reason_${key}`];
        details[key] = values[key] || null;
      }
      const body = { ...details, demographic_exceptions };
      if (!patient) return patientRecord(await post<Parameters<typeof patientRecord>[0]>(persistentPath("/patients"),
        { ...body, external_identifiers }));
      if (latest && latest !== patient) {
        for (const key of ["first_name", "middle_names", "last_name", "birth_date", "administrative_gender",
          "comments", ...demographics.map(([name]) => name)] as const) {
          if (String(values[key] ?? "") === (patient[key] ?? "")) details[key] = latest[key] || null;
        }
        for (const key of ["first_name", "last_name", "birth_date"] as const) {
          if (String(values[key] ?? "") !== (patient[key] ?? "") ||
            String(values[`reason_${key}`] ?? "") !== (patient.demographic_exceptions?.[key] ?? "")) continue;
          delete demographic_exceptions[key];
          const reason = latest.demographic_exceptions?.[key];
          if (reason) demographic_exceptions[key] = reason;
        }
        Object.assign(body, details);
      }
      return patientRecord(await api<Parameters<typeof patientRecord>[0]>(persistentPath(`/patients/${patient.id}`), {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, revision: latest?.revision,
          add_identifiers: external_identifiers.filter(item => !latest?.external_identifiers.some(existing =>
            existing.system === item.system && existing.value === item.value)) }),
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
    changed();
  }

  return <Modal title={patient ? "Edit patient details" : "Register patient"} close={cancel} size="preview-modal">
    <form onSubmit={submit} onChange={changed}>
      <div className="modal-scroll form-stack">
        <fieldset disabled={pending} className="patient-fields form-stack">
          <legend>Patient identity</legend>
          <Field label="First name"><input name="first_name" required={!persistent} defaultValue={patient?.first_name} /></Field>
          <Field label="Middle names"><input name="middle_names" defaultValue={patient?.middle_names ?? ""} /></Field>
          <Field label="Last name"><input name="last_name" required={!persistent} defaultValue={patient?.last_name} /></Field>
          <Field label="Date of birth"><input name="birth_date" type="date" required={!persistent} defaultValue={patient?.birth_date} /></Field>
          <Field label="Sex (administrative)"><select name="administrative_gender" defaultValue={patient?.administrative_gender ?? ""}>
            <option value="">Unspecified</option>
            {Object.entries(administrativeSexLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select></Field>
          {persistent ? <details><summary>Reasons for missing demographics</summary>
            {([["first_name", "first name"], ["last_name", "last name"], ["birth_date", "date of birth"]] as const)
              .map(([key, label]) => <Field label={`Reason for missing ${label}`} key={key}>
                <input name={`reason_${key}`} defaultValue={patient?.demographic_exceptions?.[key]} />
              </Field>)}
          </details> : <p className="fine-print">First name, last name and date of birth are required.</p>}
        </fieldset>
        <fieldset className="patient-fields form-stack" disabled={pending}>
          <legend>External identifiers</legend>
          {identifiers.map((item, index) => {
            const permanent = persistent && Boolean(patient && index < patient.external_identifiers.length);
            return <div className="form-stack" key={item.key}>
              <Field label={`Identifier namespace ${index + 1}`}><input placeholder="urn:example:referrer" required
                readOnly={permanent} value={item.system} onChange={event => identifierChange(item.key, "system", event.target.value)} /></Field>
              <Field label={`External identifier ${index + 1}`}><input required readOnly={permanent} value={item.value}
                onChange={event => identifierChange(item.key, "value", event.target.value)} /></Field>
              {!permanent && <button type="button" className="button secondary" onClick={() => {
                setIdentifiers(previous => previous.filter(entry => entry.key !== item.key)); changed();
              }}>Remove external identifier {index + 1}</button>}
            </div>;
          })}
          <button type="button" className="button secondary" onClick={() => {
            setIdentifiers(previous => [...previous, { key: crypto.randomUUID(), system: "", value: "" }]); changed();
          }}>Add external identifier</button>
        </fieldset>
        <details><summary>Additional demographics</summary>
          <fieldset className="patient-fields form-stack" disabled={pending}>
            {demographics.map(([key, label]) => <Field label={label} key={key}><input name={key}
              type={key === "email" ? "email" : key === "telephone" ? "tel" : "text"}
              defaultValue={patient?.[key] ?? ""} /></Field>)}
          </fieldset>
        </details>
        <Field label="Patient comments"><textarea name="comments" disabled={pending} rows={3} defaultValue={patient?.comments ?? ""} /></Field>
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
              <dt>{item.system}</dt><dd>{item.value}</dd></div>)}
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
        {matches.length > 0 && <section className="form-stack" aria-label="Potential duplicates">
          <p role="alert">Potential duplicate. Review the matching records before proceeding.</p>
          <PatientMatchesList patients={matches} select={select} disabled={pending} />
        </section>}
      </div>
      <footer className="modal-footer">
        <button type="button" className="button secondary" onClick={cancel} disabled={pending}>Cancel</button>
        <button className="button primary" disabled={pending || Boolean(recovery)}>{patient ? "Save patient details" : "Register patient"}</button>
        {matches.length > 0 && <button className="button secondary" value="distinct" disabled={pending}>
          Confirm this is a different person
        </button>}
      </footer>
    </form>
  </Modal>;
}
