import { createContext, useContext } from "react";

export interface Me { kind?: string; user: { id: number; username: string; display_name: string; role: string; must_change_password?: boolean; mfa_enabled?: boolean; sso?: boolean }; permissions: string[]; mfa_enrol_required?: boolean; }
export const AuthCtx = createContext<{ me: Me | null; can: (p: string) => boolean; logout: () => void; refresh: () => void }>({
  me: null, can: () => false, logout: () => undefined, refresh: () => undefined,
});
export const useAuth = () => useContext(AuthCtx);
