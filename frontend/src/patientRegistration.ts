import { ApiError } from "./api";

export const requiredDemographics = {
  first_name: "First name", last_name: "Last name", birth_date: "Date of birth",
} as const;
export type RequiredDemographic = keyof typeof requiredDemographics;
export type RegistrationSuggestion = { first_name?: string; last_name?: string; reference?: string };
export const requiredKeys = Object.keys(requiredDemographics) as RequiredDemographic[];

export function calendarDate(input: string): string | null {
  const iso = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(input.trim());
  const local = /^([0-9]{1,2})[./]([0-9]{1,2})[./]([0-9]{4})$/.exec(input.trim());
  const parts = iso ? iso.slice(1) : local ? [local[3], local[2].padStart(2, "0"), local[1].padStart(2, "0")] : null;
  if (!parts) return null;
  const [year, month, day] = parts;
  const y = Number(year), m = Number(month), d = Number(day);
  const leap = y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return y > 0 && d > 0 && d <= days[m - 1] ? parts.join("-") : null;
}

export const displayPatientDate = (iso: string) => iso.split("-").reverse().join(".");
export function dateCandidates(digits: string) {
  if (!/^\d{6,8}$/.test(digits)) return [];
  const year = digits.slice(-4);
  const prefix = digits.slice(0, -4);
  return [...new Set([1, 2].map(dayLength => calendarDate(
    `${prefix.slice(0, dayLength)}.${prefix.slice(dayLength)}.${year}`,
  )).filter((date): date is string => date !== null))];
}
export function pastedPatientDate(input: string): string | null {
  const date = input.trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(date)) return displayPatientDate(date);
  if (/^\d{0,2}(?:[./]\d{0,2}(?:[./]\d{0,4})?)?$/.test(date)) return date.replaceAll("/", ".");
  if (!/^\d{3,8}$/.test(date)) return null;
  const candidates = dateCandidates(date);
  if (candidates.length > 1 || date.length < 8 && !candidates.length) return date;
  return candidates.length === 1 ? displayPatientDate(candidates[0]) :
    [date.slice(0, 2), date.slice(2, 4), date.slice(4)].join(".");
}

type DateSegments = [day: string, month: string, year: string];
const dateSegmentCapacity = [2, 2, 4] as const;

export function editPatientDate(value: string, start: number, end: number, key: string) {
  if (value && start === 0 && end === value.length && /^[0-9]$/.test(key)) return editPatientDate("", 0, 0, key);
  const parts = value.split(".");
  const segments: DateSegments = [parts[0] ?? "", parts[1] ?? "", parts[2] ?? ""];
  // An unresolved compact paste has no established segment boundaries.
  if (segments[0].length > 2) {
    if (start !== 0 || end !== value.length) {
      if (key === "Backspace" && start === end) start = Math.max(0, start - 1);
      else if (key === "Delete" && start === end) end++;
      const text = key === "Backspace" || key === "Delete" ? value.slice(0, start) + value.slice(end) : value;
      return { text, caret: start };
    }
    segments[0] = "";
  }
  const offsets = [0, segments[0].length + 1, segments[0].length + segments[1].length + 2];
  const removing = key === "Backspace" || key === "Delete";
  if (removing && start === end) {
    if (key === "Backspace") {
      if (!start) return { text: value, caret: start };
      start -= value[start - 1] === "." ? 2 : 1;
    } else {
      end += value[end] === "." ? 2 : 1;
    }
  }
  if (start <= 0 && end >= value.length && removing) return { text: "", caret: 0 };
  const segment = start >= offsets[2] ? 2 : start >= offsets[1] ? 1 : 0;
  const index = Math.max(0, start - offsets[segment]);
  if ((key === "." || key === "/") && segment === 2 && segments[2].length > 0 && segments[2].length < 4) {
    return { text: value, caret: start, invalidSeparator: true };
  }
  let last = Math.max(parts.length - 1, segment);
  for (const [i, offset] of offsets.entries()) {
    const from = Math.max(start - offset, 0);
    const to = Math.max(end - offset, from);
    segments[i] = segments[i].slice(0, from) + segments[i].slice(to);
  }
  let next = segment;
  let caret = index;
  const current = segments[segment];
  if (!removing) {
    if (key === "." || key === "/") {
      if (segment < 2 && current.length && Number(current) > 0 && Number(current) <= (segment ? 12 : 31)) {
        segments[segment] = current.padStart(2, "0");
        next++;
        caret = 0;
      }
    } else if (current.length < dateSegmentCapacity[segment]) {
      segments[segment] = current.slice(0, index) + key + current.slice(index);
      caret++;
      const part = segments[segment];
      if (segment < 2 && (part.length === 2 || Number(part) > (segment ? 1 : 3))) {
        segments[segment] = part.padStart(2, "0");
        next++;
        caret = 0;
      }
    }
  }
  last = Math.max(last, next);
  if (segments.every(part => !part)) return { text: "", caret: 0 };
  const text = segments.slice(0, last + 1).join(".");
  return { text, caret: segments.slice(0, next).reduce((sum, part) => sum + part.length + 1, caret) };
}
export function todayCalendar(persistent: boolean, laboratoryTimezone = "Europe/Berlin") {
  const parts = new Intl.DateTimeFormat("en", { year: "numeric", month: "2-digit", day: "2-digit",
    timeZone: persistent ? laboratoryTimezone : undefined }).formatToParts(new Date());
  return ["year", "month", "day"].map(type => parts.find(part => part.type === type)?.value).join("-");
}

export function capitalizePatientName(value: string) {
  // Preserve compound names, surname particles and existing capitalization.
  if (!/^\p{Ll}[\p{Ll}\p{M}]*$/u.test(value) || /^(mc|mac)|^(van|von|de|da|di|du|la|le|al)$/i.test(value)) return null;
  const [first, ...rest] = [...value];
  const upper = first.toUpperCase();
  return [...upper].length === 1 && upper !== first ? upper + rest.join("") : null;
}

export function automaticPatientName(value: string, previousAutomatic?: string, saved?: string | null) {
  if (value === previousAutomatic || value === saved) return null;
  return capitalizePatientName(value);
}

export function patientFieldErrors(cause: unknown, additional: Record<string, string>, addedIndexes: number[]): {
  fields: Record<string, string>; form: boolean;
} | null {
  if (!(cause instanceof ApiError)) return null;
  const detail = cause.detail as { issues?: unknown };
  const issues = Array.isArray(detail?.issues) ? detail.issues : Array.isArray(detail) ? detail : null;
  if (!issues) return null;
  const fields: Record<string, string> = {};
  const labels: Record<string, string> = { ...requiredDemographics, middle_names: "Middle names",
    administrative_gender: "Sex (administrative)", comments: "Patient comments", ...additional };
  let form = false;
  for (const issue of issues) {
    const path = issue.path ?? issue.loc;
    if (!Array.isArray(path)) { form = true; continue; }
    const field = path.at(-1);
    const normalized = field === "given_names" ? "first_name" : field === "family_name" ? "last_name" : field;
    const external = path.findIndex(part => part === "external_identifiers" || part === "add_identifiers");
    if (external >= 0 && typeof path[external + 1] === "number" && (field === "system" || field === "value")) {
      const position = path[external + 1];
      const index = path[external] === "add_identifiers" ? addedIndexes[position] : position;
      if (index === undefined) { form = true; continue; }
      fields["identifier_" + index + "_" + field] = "Enter a valid " +
        (field === "system" ? "issuing authority for external patient number " : "external patient number ") + (index + 1) + ".";
    } else if (typeof normalized === "string" && Object.hasOwn(labels, normalized)) {
      const label = labels[normalized];
      fields[normalized] = issue.code === "demographic_required" ? "Enter " + label + " or supply a reason."
        : issue.code === "exception_with_value" ? "Remove the reason or clear " + label + "."
        : normalized === "birth_date"
          ? issue.code === "future_birth" || /future/i.test(issue.msg ?? "")
            ? "Date of birth cannot be in the future." : "Enter a valid Date of birth in DD.MM.YYYY format."
          : "Enter a valid " + label + ".";
    } else form = true;
  }
  return { fields, form };
}
