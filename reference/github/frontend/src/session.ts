// Signed-in account shared by every page; refreshed after sign-in and sign-out.
import { useEffect, useState } from "react";
import { del, get, post } from "./http";

export type SessionUser = { id: number; username: string; email: string };
let user: SessionUser | null = null;
let loaded = false;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach(l => l());

export async function refreshSession() {
  const result = await get<{ user: SessionUser | null }>("/api/session");
  user = result.ok ? result.data.user : null;
  loaded = true;
  emit();
}
export async function signIn(login: string, password: string) {
  const result = await post<{ user: SessionUser }>("/api/session", { login, password });
  if (result.ok) { user = result.data.user; loaded = true; emit(); }
  return result;
}
export async function signOut() {
  await del("/api/session");
  user = null;
  emit();
}
export function useSession(): { user: SessionUser | null; loaded: boolean } {
  const [, setTick] = useState(0);
  useEffect(() => {
    const listener = () => setTick(t => t + 1);
    listeners.add(listener);
    if (!loaded) void refreshSession();
    return () => { listeners.delete(listener); };
  }, []);
  return { user, loaded };
}
