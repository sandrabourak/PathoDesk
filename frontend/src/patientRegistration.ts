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
export function maskPatientDate(input: string): string | null {
  const date = input.trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(date)) return displayPatientDate(date);
  if (!/^[\d.]*$/.test(date)) return null;
  const digits = date.replaceAll(".", "");
  if (digits.length > 8) return null;
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4)].filter(Boolean).join(".");
}
export function todayCalendar(persistent: boolean) {
  const parts = new Intl.DateTimeFormat("en", { year: "numeric", month: "2-digit", day: "2-digit",
    timeZone: persistent ? "Europe/Berlin" : undefined }).formatToParts(new Date());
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
