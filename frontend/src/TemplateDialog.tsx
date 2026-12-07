import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";
import {
  matchesTemplateContext, sectionNames, type ChoiceInput, type Section, type Specimen, type SpecimenName, type TemplateCommit,
  type TemplateContribution, type TemplateForm, type TemplateInput, type TemplateMode,
} from "./report";
import type { TextRange } from "./templateText";
import { ErrorText, Field, Icon, Modal } from "./ui";

type Selection = string | number | { other: string } | (string | { other: string })[];

export type TemplateSummary = {
  id: string;
  label: string;
  section: Section;
  version: string;
  clinical_review_status: string;
  default_mode: TemplateMode;
  applicability: { specimen_types: string[]; anatomical_sources: string[]; specimen_names: SpecimenName[] };
};
type Element = {
  id: string;
  label: string;
  kind: "integer" | "decimal" | "range" | "text" | "date" | "single_choice" | "multiple_choice";
  category: string | null;
  group: string | null;
  guidance: string | null;
  required: boolean;
  when: { field: string; equals: string | number } | null;
  choices: string[];
  allow_other: boolean;
  unit: string | null;
  minimum: string | null;
  maximum: string | null;
};
type Template = TemplateSummary & { elements: Element[] };
type TemplateChoice = { key: string; templateId: string; label: string; saved?: TemplateContribution };

function templateChoices(summaries: TemplateSummary[], contributions: TemplateContribution[], specimen?: Specimen): TemplateChoice[] {
  const savedChoices = new Set<string>();
  const choices = summaries.map(summary => {
    const saved = contributions.find(item => item.context.specimenId === specimen?.id && item.templateId === summary.id);
    if (saved) savedChoices.add(saved.id);
    const label = summary.section === "diagnosis"
      ? `${summary.label} (${saved ? "saved for" : "new for"} Specimen ${saved?.context.specimenIdentifier || specimen?.identifier || "(unlabelled)"})`
      : saved && saved.context.catalogName !== specimen?.template_specimen_name
      ? `${summary.label} (saved for ${saved.context.catalogName})` : summary.label;
    return { key: summary.id, templateId: summary.id, label, saved };
  });
  for (const saved of contributions) {
    if (savedChoices.has(saved.id)) continue;
    const label = summaries.find(item => item.id === saved.templateId)?.label ?? saved.templateId;
    choices.push({ key: saved.id, templateId: saved.templateId, saved,
      label: `${label} (saved for Specimen ${saved.context.specimenIdentifier || "(unlabelled)"}, ${saved.context.catalogName})` });
  }
  return choices;
}

function serialized(element: Element, value: TemplateInput | undefined): Selection | undefined {
  if (value === undefined) return undefined;
  if (typeof value === "string") {
    const text = value.trim();
    if (!text) return undefined;
    if (element.kind !== "integer") return text;
    const integer = Number(text);
    return /^[+-]?\d+$/.test(text) && Number.isSafeInteger(integer) ? integer : text;
  }
  if (Array.isArray(value)) return value.some(item => item.trim()) ? value.map(item => item.trim()) : undefined;
  const choices = [...element.choices, null].filter(choice => value.choices.includes(choice))
    .map(choice => choice ?? { other: value.other.trim() });
  return element.kind === "single_choice" ? choices[0] : choices.length ? choices : undefined;
}

function activeElements(template: Template | null, optional: string[], input: Record<string, TemplateInput>) {
  const values: Record<string, Selection> = {};
  const active = [];
  for (const element of template?.elements ?? []) {
    if (element.when && values[element.when.field] !== element.when.equals) continue;
    const included = element.required || optional.includes(element.id);
    active.push({ element, included });
    const value = included ? serialized(element, input[element.id]) : undefined;
    if (value !== undefined) values[element.id] = value;
  }
  return { active, values };
}

function ElementInput({ element, value, update }: {
  element: Element; value?: TemplateInput; update: (value: TemplateInput) => void;
}) {
  const { label, kind, choices, allow_other, unit } = element;
  const labelWithUnit = unit ? `${label} (${unit})` : label;
  if (kind === "single_choice" || kind === "multiple_choice") {
    const current: ChoiceInput = value && typeof value === "object" && !Array.isArray(value)
      ? value : { choices: [], other: "" };
    const options = allow_other ? [...choices, null] : choices;
    return <>
      {kind === "single_choice"
        ? <Field label={label}>
          <select value={current.choices.length ? options.indexOf(current.choices[0]) : ""} onChange={event => update({
            ...current, choices: event.target.value === "" ? [] : [options[Number(event.target.value)]],
          })}>
            <option value="">Select an option</option>
            {options.map((choice, index) => <option key={index} value={index}>{choice ?? "Other (specify)"}</option>)}
          </select>
        </Field>
        : <fieldset className="choice-group">
          <legend>{label}</legend>
          {options.map((choice, index) => <label key={index}><input type="checkbox"
            checked={current.choices.includes(choice)} onChange={event => update({
              ...current, choices: event.target.checked
                ? [...current.choices, choice] : current.choices.filter(item => item !== choice),
            })} />{choice ?? "Other (specify)"}</label>)}
        </fieldset>}
      {allow_other && current.choices.includes(null) &&
        <Field label={`Specify other ${label.toLowerCase()}`}><input value={current.other}
          onChange={event => update({ ...current, other: event.target.value })} /></Field>}
    </>;
  }

  if (kind === "range") {
    const endpoints = Array.isArray(value) ? value : ["", ""];
    return <fieldset className="range-fields"><legend>{labelWithUnit}</legend>
      {["Lower end", "Upper end"].map((end, index) => <Field label={`${label} ${end.toLowerCase()}`} key={end}>
        <input inputMode="decimal" value={endpoints[index]} onChange={event =>
          update(endpoints.map((part, position) => position === index ? event.target.value : part))} />
      </Field>)}
    </fieldset>;
  }

  return <Field label={labelWithUnit}>{kind === "text"
    ? <textarea rows={2} value={typeof value === "string" ? value : ""} onChange={event => update(event.target.value)} />
    : <input type={kind === "date" ? "date" : "text"} inputMode={kind === "integer" ? "numeric" : kind === "decimal" ? "decimal" : undefined} value={typeof value === "string" ? value : ""}
      onChange={event => update(event.target.value)} />}</Field>;
}

export function TemplateDialog({ specimen, specimens, section, current, contributions, onClose, onCommit, archivedPaths }: {
  specimen?: Specimen; specimens: Specimen[]; section: Section; current: string; contributions: TemplateContribution[];
  onClose: () => void; onCommit: (commit: TemplateCommit) => void;
  archivedPaths?: Record<string, string>;
}) {
  const [choices, setChoices] = useState<TemplateChoice[] | null>(null);
  const [choice, setChoice] = useState<TemplateChoice | null>(null);
  const [template, setTemplate] = useState<Template | null>(null);
  const [loadError, setLoadError] = useState("");
  const [optional, setOptional] = useState<string[]>([]);
  const [inputs, setInputs] = useState<Record<string, TemplateInput>>({});
  const [mode, setMode] = useState<TemplateMode>("narrative");
  const [manualText, setManualText] = useState<string | null>(null);
  const [manualBasis, setManualBasis] = useState<string | null>(null);
  const [pendingInsert, setPendingInsert] = useState<{ kind: "insert" | "review"; form: TemplateForm; text: string } | null>(null);
  const [range, setRange] = useState<TextRange | null>(null);
  const [commitError, setCommitError] = useState("");
  const [result, setResult] = useState<{ key: string; text?: string; error?: string } | null>(null);
  const cancelInsertion = useRef<HTMLButtonElement>(null);
  const insertButton = useRef<HTMLButtonElement>(null);
  const hadPendingInsert = useRef(false);
  const confirmedName = specimen?.template_specimen_name;
  const saved = choice?.saved;
  const archivedPath = saved ? archivedPaths?.[saved.id] : undefined;
  const context = saved?.context ?? (specimen && confirmedName ? {
    specimenId: specimen.id, specimenIdentifier: specimen.identifier, catalogName: confirmedName,
    specimenType: specimen.specimen_type, anatomicalSource: specimen.anatomical_source,
  } : null);
  const otherContent = contributions.some(item => item !== saved && item.location.kind !== "deleted");
  const incompatible = saved?.owner.scope === "specimen" && !matchesTemplateContext(specimen, saved.context);
  const originalSpecimen = saved && specimens.find(item => item.id === saved.context.specimenId);
  const sharedContextChanged = saved?.owner.scope === "report" && !matchesTemplateContext(originalSpecimen, saved.context);

  function activate(next: TemplateChoice | null) {
    if (next === choice) return;
    setChoice(next);
    setTemplate(null);
    setResult(null);
    setLoadError("");
    setCommitError("");
  }

  useEffect(() => {
    if (pendingInsert !== null) cancelInsertion.current?.focus();
    else if (hadPendingInsert.current) insertButton.current?.focus();
    hadPendingInsert.current = pendingInsert !== null;
  }, [pendingInsert]);

  useEffect(() => {
    const controller = new AbortController();
    function show(items: TemplateSummary[]) {
      if (controller.signal.aborted) return;
      const options = templateChoices(items, contributions, specimen);
      setChoices(options);
      const currentSaved = [...contributions].reverse().filter(item => item.context.specimenId === specimen?.id);
      const recent = currentSaved.find(item => items.some(summary => summary.id === item.templateId)) ?? currentSaved[0];
      activate((recent && options.find(item => item.saved?.id === recent.id)) ?? options[0] ?? null);
    }
    if (!confirmedName) show([]);
    else {
      const query = new URLSearchParams({ section, template_specimen_name: confirmedName });
      api<TemplateSummary[]>(`/templates?${query}`, { signal: controller.signal }).then(show).catch(error => {
        if (controller.signal.aborted) return;
        show([]);
        setLoadError(errorMessage(error));
      });
    }
    return () => controller.abort();
  }, [section, confirmedName]);

  useEffect(() => {
    if (!choice) return;
    const controller = new AbortController();
    const original = choice.saved;
    const unavailable = original && `The original template version (${original.templateVersion}) is unavailable. Its original applicability cannot be verified. The saved form and report text are preserved.`;
    api<Template>(archivedPath ?? `/templates/${choice.templateId}`, { signal: controller.signal }).then(definition => {
      if (controller.signal.aborted) return;
      if (definition.id !== choice.templateId) {
        setLoadError(unavailable || "The selected template is unavailable.");
        return;
      }
      if (original && original.templateVersion !== definition.version) {
        setLoadError(`The original template version (${original.templateVersion}) differs from the installed version (${definition.version}). Applicability to the original context is unverified. The saved form and report text are preserved.`);
        return;
      }
      if (original && (definition.section !== section || !definition.applicability.specimen_names.some(entry =>
        entry.name === original.context.catalogName && entry.specimen_type === original.context.specimenType &&
        entry.anatomical_source === original.context.anatomicalSource))) {
        setLoadError("The original specimen applicability could not be verified against this template definition.");
        return;
      }
      setOptional(original?.optional ?? []);
      setInputs(original?.inputs ?? {});
      setMode(original?.mode ?? definition.default_mode);
      setManualText(original && original.insertedText !== original.generatedText ? original.insertedText : null);
      setManualBasis(original ? "restoring" : null);
      setTemplate(definition);
    }).catch(error => { if (!controller.signal.aborted) setLoadError(unavailable || errorMessage(error)); });
    return () => controller.abort();
  }, [choice, archivedPath]);

  const readyTemplate = incompatible ? null : template;
  const { active, values } = activeElements(readyTemplate, optional, inputs);
  const payload = JSON.stringify({ template_specimen_name: context?.catalogName, template_version: readyTemplate?.version,
    section, selections: values, mode });
  const requestId = context ? readyTemplate?.id : null;
  const requestKey = `${choice?.key}:${payload}`;
  useEffect(() => {
    if (!requestId) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api<{ text: string }>(`${archivedPath ?? `/templates/${requestId}`}/generate`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: payload, signal: controller.signal,
      }).then(data => {
        if (!controller.signal.aborted) setResult({ key: requestKey, text: data.text });
      }).catch(error => {
        if (!controller.signal.aborted) setResult({ key: requestKey, error: errorMessage(error) });
      });
    }, 220);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [payload, requestId, requestKey, archivedPath]);

  const currentResult = result?.key === requestKey ? result : null;
  const preview = manualText ?? currentResult?.text ?? "";
  const staleManual = manualText !== null && manualBasis !== requestKey && manualBasis !== "restoring";
  useEffect(() => {
    if (readyTemplate && manualBasis === "restoring") setManualBasis(requestKey);
  }, [readyTemplate, manualBasis, requestKey]);

  function apply(form: TemplateForm, placement: TemplateCommit["placement"], expectedText = current) {
    if (!context) return;
    try {
      onCommit({ form, placement, expectedText, context, contributionId: saved?.id });
    } catch (error) {
      setCommitError(errorMessage(error));
    }
  }

  function confirm() {
    if (!readyTemplate || currentResult?.text === undefined || staleManual) return;
    const form: TemplateForm = {
      templateId: readyTemplate.id, templateVersion: readyTemplate.version,
      mode, generatedText: currentResult.text, insertedText: preview.trim(),
      optional, inputs,
    };
    setCommitError("");
    if (saved?.location.kind === "intact") {
      apply(form, "update");
    } else if (saved) {
      setRange(null);
      setPendingInsert({ kind: "review", form, text: current });
    } else if (current.trim()) {
      setPendingInsert({ kind: "insert", form, text: current });
    } else {
      apply(form, current ? "append" : "replace");
    }
  }
  const availableGroups = active.reduce<Record<string, typeof active>>((groups, item) => {
    const heading = [item.element.category, item.element.group].filter(Boolean).join(" / ") || "Reporting elements";
    (groups[heading] ??= []).push(item);
    return groups;
  }, Object.create(null));

  const subtitle = specimen
    ? [specimen.specimen_name.trim(), `Specimen ${specimen.identifier || "(unlabelled)"}`].filter(Boolean).join(", ")
    : undefined;
  return <Modal title={`${sectionNames[section]} template`}
    subtitle={subtitle} close={onClose} size="template-modal">
    <div className="modal-scroll template-content" inert={pendingInsert !== null} hidden={pendingInsert?.kind === "review"}>
      <ErrorText message={loadError} />
      {incompatible && <ErrorText message="This saved template was completed for a different specimen context. Review the retained findings in the report editor. Regeneration and template updates are unavailable." />}
      {!confirmedName && specimen && <p className="empty-note">No template is associated with this specimen name. You can write the section manually or select a name from the specimen suggestions.</p>}
      {confirmedName && choices === null && !loadError && <p role="status">Loading applicable templates…</p>}
      {confirmedName && choices?.length === 0 && !loadError && <p className="empty-note">No templates match this specimen and report section. You can write the section manually.</p>}
      {!!choices?.length && <>
          <div className="template-columns">
            <aside className="template-elements">
              <Field label="Applicable template"><select value={choice?.key ?? ""} onChange={event => {
                const selected = choices.find(item => item.key === event.target.value);
                if (selected) activate(selected);
              }}>
                {choices.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}
              </select></Field>
              {readyTemplate && <p className="selected-template-name" aria-hidden="true">{readyTemplate.label}</p>}
              {readyTemplate && <p className="fine-print">{readyTemplate.clinical_review_status}</p>}
              {saved &&
                <p className="fine-print">Original template context: Specimen {saved.context.specimenIdentifier || "(unlabelled)"}, {saved.context.catalogName}.</p>}
              {sharedContextChanged && <p className="fine-print">
                {originalSpecimen ? "The original specimen context has changed." : "The original specimen was removed."}
                {" Review the retained shared text in its original context."}
              </p>}
              {saved && (incompatible || loadError) && <details>
                <summary>View saved template response</summary>
                <Field label="Saved form values"><textarea readOnly rows={5}
                  value={JSON.stringify({ optional: saved.optional, inputs: saved.inputs, mode: saved.mode }, null, 2)} /></Field>
                <Field label="Previously inserted text"><textarea readOnly rows={3} value={saved.insertedText} /></Field>
              </details>}
              <h3>Available elements</h3>
              <div className="available-elements-list">
                {Object.entries(availableGroups).map(([group, items]) => <section key={group} className="element-group">
                  <h4>{group}</h4>
                  {items.map(({ element, included }) => (
                    <div key={element.id} className={`element-option ${included ? "included" : ""}`}>
                      <span>{element.label}{element.required && <small>Required</small>}</span>
                      {element.required ? <Icon name="check" size={16} /> : <button type="button" className="icon-button"
                        aria-label={`${included ? "Remove" : "Add"} ${element.label}`}
                        title={`${included ? "Remove" : "Add"} ${element.label}`}
                        onClick={() => {
                          setOptional(previous => included ? previous.filter(id => id !== element.id) : [...previous, element.id]);
                          if (included) setInputs(previous => {
                            const next = { ...previous }; delete next[element.id]; return next;
                          });
                        }}><Icon name={included ? "minus" : "plus"} size={16} /></button>}
                    </div>
                  ))}
                </section>)}
              </div>
            </aside>
            <section className="selected-elements" aria-label="Selected reporting elements">
              <h3>Selected elements</h3>
              {readyTemplate && active.every(item => !item.included) &&
                <p className="muted">Add an optional element to enter a finding.</p>}
              {active.filter(item => item.included).map(({ element }) => <div className="selected-field" key={element.id}>
                {element.guidance && <p className="fine-print">{element.guidance}</p>}
                <ElementInput element={element} value={inputs[element.id]}
                  update={value => setInputs(previous => ({ ...previous, [element.id]: value }))} />
              </div>)}
            </section>
          </div>
          {readyTemplate && <section className="template-preview">
            <div className="preview-heading">
              <h3>Generated text</h3>
              <Field label="Output format"><select value={mode} onChange={event => setMode(event.target.value as TemplateMode)}>
                <option value="narrative">Narrative</option><option value="synoptic">Synoptic</option>
              </select></Field>
            </div>
            <ErrorText message={currentResult?.error ?? ""} />
            <Field label="Editable generated text"><textarea rows={4} value={preview}
              placeholder="Generated text appears here as you enter values."
              onChange={event => { setManualText(event.target.value); setManualBasis(requestKey); }} /></Field>
            {staleManual && <button type="button" className="button secondary"
              onClick={() => setManualBasis(requestKey)}>Keep edited preview</button>}
            {saved && saved.location.kind !== "intact" && <p className="fine-print">
              {saved.location.kind === "deleted" ? "The previous contribution was removed." : "The previous contribution could not be located reliably."}
              {" Choose where to apply the updated text."}
            </p>}
            <p className="fine-print" role="status">
              {manualText !== null ? "Manual edits are protected. Regenerate text to replace them with the current selections."
                : currentResult === null ? "Updating preview…" : "Review generated text before inserting it."}
            </p>
          </section>}
        </>}
    </div>
    {pendingInsert?.kind === "review" && <div className="modal-scroll template-content">
      <p>Select the exact text to replace, or place the cursor where you want to insert the update. Review the current text for any previous findings.</p>
      <Field label="Current report text"><textarea rows={5} readOnly value={pendingInsert.text}
        onSelect={event => setRange({ start: event.currentTarget.selectionStart, end: event.currentTarget.selectionEnd })}
        onClick={event => setRange({ start: event.currentTarget.selectionStart, end: event.currentTarget.selectionEnd })} /></Field>
      <Field label="Proposed template text"><textarea rows={4} readOnly value={pendingInsert.form.insertedText} /></Field>
    </div>}
    <ErrorText message={commitError} />
    <footer className="modal-footer">
      {pendingInsert
        ? <>
          {pendingInsert.kind === "insert" && <span className="footer-message">This section already contains text.</span>}
          <button type="button" ref={cancelInsertion} className="button secondary"
            onClick={() => { setPendingInsert(null); setCommitError(""); }}>
            {pendingInsert.kind === "insert" ? "Cancel insertion" : "Cancel update"}
          </button>
          {pendingInsert.kind === "insert" ? <>
            <button type="button" className="button secondary" disabled={otherContent}
              onClick={() => apply(pendingInsert.form, "replace", pendingInsert.text)}>Replace</button>
            <button type="button" className="button primary"
              onClick={() => apply(pendingInsert.form, "append", pendingInsert.text)}>Append</button>
          </> : <button type="button" className="button primary"
            disabled={!range || (range.start === range.end && !pendingInsert.form.insertedText)}
            onClick={() => { if (range) apply(pendingInsert.form, range, pendingInsert.text); }}>
            {range && range.start === range.end ? "Insert at cursor" : "Apply to selection"}
          </button>}
        </>
        : <><button type="button" className="button secondary" onClick={onClose}>Cancel</button>
          <button type="button" className="button secondary" disabled={manualText === null || currentResult?.text === undefined}
            onClick={() => setManualText(null)}>Regenerate text</button>
          <button type="button" ref={insertButton} className="button primary"
            disabled={!readyTemplate || currentResult?.text === undefined || staleManual || (!saved && !preview.trim())}
            onClick={confirm}>{saved ? "Update template" : "Insert into report"}</button></>}
    </footer>
  </Modal>;
}
