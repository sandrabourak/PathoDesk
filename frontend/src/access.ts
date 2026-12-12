import { createContext, useContext } from "react";

export type SignOutGuard = { canSave: boolean; save: () => Promise<boolean> };
type Access = { id: string; permissions?: string[]; locked?: boolean; workspace_preferences?: boolean;
  registerSignOut?: (guard: SignOutGuard) => () => void };
export const AccessContext = createContext<Access | undefined>(undefined);

export function useAccess() {
  const account = useContext(AccessContext);
  return {
    id: account?.id,
    available: !account?.locked,
    managed: account?.permissions !== undefined,
    workspacePreferences: account?.workspace_preferences === true,
    registerSignOut: account?.registerSignOut,
    can: (code: string) => account?.permissions?.includes(code) ?? true,
  };
}
