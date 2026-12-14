import { useEffect, useState } from "react";
import { api } from "./api";
import { restoreDraft } from "./draftSerialization";
import type { StoredReport } from "./Patients";
import type { StorageMode } from "./persistence";
import { displayPatientDate } from "./patientRegistration";
import { primaryPatientIdentifier } from "./report";
import { ReportStatusBadge } from "./ReportStatus";

export type RecentAccess = { id: string; openedAt: number } & Partial<RecentDetails>;
type RecentDetails = {
  accession: string; patientId: string; patient: string; laboratory: string; birth: string;
  specimens: string[]; received?: string | null; status: string; modified?: string; pathologist?: string;
  assigned_pathologist_id?: string | null; assigned_pathologist_name?: string | null;
};

async function details(id: string, signal: AbortSignal): Promise<RecentDetails> {
  const stored = await api<StoredReport>(`/reports/drafts/${id}`, { signal });
  const draft = restoreDraft(stored.draft);
  return { accession: draft.accession, patientId: draft.patientId,
    patient: [draft.givenNames, draft.familyName].filter(Boolean).join(" "),
    laboratory: primaryPatientIdentifier(draft)?.value ?? "", birth: draft.birthDate,
    specimens: draft.specimens.map(item => item.specimen_name || item.identifier),
    received: draft.dateReceived, status: "Draft", modified: stored.modified_at, pathologist: draft.pathologist };
}

export function RecentReports({ entries, storage, dirtyId, open, patient, active, clear }: {
  entries: RecentAccess[]; storage: StorageMode; dirtyId?: string;
  active: boolean;
  open: (id: string) => void; patient: (id: string) => void;
  clear?: () => Promise<void>;
}) {
  const [filter, setFilter] = useState("");
  const [records, setRecords] = useState<Record<string, RecentDetails | null>>({});
  useEffect(() => {
    if (!active || storage !== "temporary") return;
    const controller = new AbortController();
    for (const { id } of entries) {
      details(id, controller.signal).then(
        record => { if (!controller.signal.aborted) setRecords(previous => ({ ...previous, [id]: record })); },
        () => { if (!controller.signal.aborted) setRecords(previous => ({ ...previous, [id]: null })); },
      );
    }
    return () => controller.abort();
  }, [entries, storage, active]);
  const query = filter.trim().toLocaleLowerCase();
  const recordFor = (entry: RecentAccess) => storage === "persistent" ?
    entry.specimens ? entry as RecentAccess & RecentDetails : null : records[entry.id];
  const shown = entries.filter(entry => {
    const row = recordFor(entry);
    return !query || (row && [row.accession, row.patient, row.laboratory].some(value => value.toLocaleLowerCase().includes(query)));
  });
  return <section className="panel patient-panel" aria-labelledby="recent-reports-title">
    <h2 id="recent-reports-title">Recently opened reports</h2>
    {clear && entries.length > 0 && <button className="button secondary" onClick={() => void clear()}>Clear recent reports</button>}
    <label className="field">Filter recent reports<input type="search" value={filter}
      onChange={event => setFilter(event.target.value)} /></label>
    {storage === "unavailable" ? <p>Report storage is unavailable.</p> :
      entries.length === 0 ? <p>{clear ? "No recently opened reports." : "No reports opened in this session."}</p> :
      shown.length === 0 ? <p>No matching recent reports.</p> : <ul className="patient-results">
        {shown.map(entry => {
          const { id, openedAt } = entry;
          const item = recordFor(entry);
          return <li key={id} className="form-stack">
            {item ? <>
              <h3>{item.accession} · {item.patient || "Patient details unavailable"}</h3>
              <p>{[item.laboratory, displayPatientDate(item.birth), item.specimens.filter(Boolean).join(", "),
                item.received && `Received ${displayPatientDate(item.received)}`, item.pathologist].filter(Boolean).join(" · ")} <ReportStatusBadge status={item.status} /></p>
              {item.assigned_pathologist_id !== undefined &&
                <p>{item.assigned_pathologist_id ? `Assigned to ${item.assigned_pathologist_name ?? "a pathologist"}` : "Unassigned"}</p>}
              <p>Last opened {new Date(openedAt).toLocaleString()}
                {item.modified && ` · Modified ${new Date(item.modified).toLocaleString()}`}</p>
              {dirtyId === id && <p>Unsaved changes</p>}
              <div className="workspace-actions">
                <button type="button" className="button secondary" onClick={() => open(id)}>Open report {item.accession}</button>
                <button type="button" className="button secondary" onClick={() => patient(item.patientId)}>Open patient record</button>
              </div>
            </> : item === null ? <p>Recent report details are unavailable.</p> : <p role="status">Loading report details…</p>}
          </li>;
        })}
      </ul>}
  </section>;
}
