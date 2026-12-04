import { createContext, useContext, type ReactNode } from "react";
import { db } from "./db";

export type AppUser = { id: string; email: string | null; name?: string | null };
type AuthState = { user: AppUser | null; loading: boolean };
const Ctx = createContext<AuthState>({ user: null, loading: true });

export function AuthProvider({ children }: { children: ReactNode }) {
  const { isLoading, user } = db.useAuth();
  const { data } = db.useQuery(user ? { $users: { $: { where: { id: user.id } } } } : null);
  const name = data?.$users?.[0]?.name ?? null;
  const value: AuthState = { loading: isLoading, user: user ? { id: user.id, email: user.email ?? null, name } : null };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);

export const signOut = () => db.auth.signOut();

export const displayName = (u: AppUser | null) => u?.name || u?.email?.split("@")[0] || "You";
