import { createContext, useContext } from "react";

export type SignOutGuard = { canSave: boolean; save: () => Promise<boolean> };
type Access = { can_have_cases?: boolean; roles?: string[]; id: string; permissions?: string[]; locked?: boolean; workspace_preferences?: boolean;
  registerSignOut?: (guard: SignOutGuard) => () => void };
export const AccessContext = createContext<Access | undefined>(undefined);

export function useAccess() {
  const account = useContext(AccessContext);
  const can = (code: string) => account?.permissions?.includes(code) ?? true;
  return {
    id: account?.id,
    personalCases: account?.can_have_cases ?? account?.roles?.includes("Pathologist") ?? false,
    scope: JSON.stringify([account?.id, account?.permissions, account?.roles, account?.can_have_cases]),
    available: !account?.locked,
    managed: account?.permissions !== undefined,
    workspacePreferences: account?.workspace_preferences === true,
    registerSignOut: account?.registerSignOut,
    can,
    registry: can("patient.read") && can("case.read") && (can("report.read") || can("case.prepare")),
  };
}
