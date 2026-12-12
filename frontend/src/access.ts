import { createContext, useContext } from "react";

type Access = { id: string; permissions?: string[]; locked?: boolean; workspace_preferences?: boolean };
export const AccessContext = createContext<Access | undefined>(undefined);

export function useAccess() {
  const account = useContext(AccessContext);
  return {
    id: account?.id,
    available: !account?.locked,
    managed: account?.permissions !== undefined,
    workspacePreferences: account?.workspace_preferences === true,
    can: (code: string) => account?.permissions?.includes(code) ?? true,
  };
}
