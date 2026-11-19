import type { UiTriggerContext } from "../ui-runtime";

export const field = (context: UiTriggerContext, name: string) => String(context.data[name] ?? "");
export const errorOf = (body: unknown) => String((body as { error?: string } | null)?.error ?? "The request could not be completed.");
export const array = <T,>(value: unknown) => (Array.isArray(value) ? value as T[] : []);
export const CITIES = ["Shanghai", "Beijing", "Yancheng", "Lhasa"];

export async function loadSession(context: UiTriggerContext) {
  const response = await context.api("API-session-current");
  if (response.status === 200) context.update({ user: (response.body as { user: unknown }).user });
  return (context.data.user ?? null) as { id: number; name: string } | null;
}

// Personal-center pages require a session; anonymous visitors are sent to login.
export async function requireUser(context: UiTriggerContext) {
  const current = await loadSession(context);
  if (!current) context.navigate("login");
  return current;
}

export async function loadProfile(context: UiTriggerContext) {
  const response = await context.api("API-profile-get");
  if (response.status === 200) context.update({ profile: (response.body as { profile: unknown }).profile });
}

export async function loadPassengers(context: UiTriggerContext) {
  const response = await context.api("API-passenger-list");
  if (response.status === 200) context.update({ passengers: (response.body as { passengers: unknown[] }).passengers });
}

export function validateSearch(context: UiTriggerContext) {
  const from = field(context, "search.from").trim(), to = field(context, "search.to").trim(), date = field(context, "search.date").trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date < "2026-07-21" || date > "2026-08-04") return "Please choose a departure date from 2026-07-21 through 2026-08-04.";
  if (!CITIES.includes(from)) return "Please enter a valid departure place.";
  if (!CITIES.includes(to)) return "Please enter a valid arrival place.";
  return "";
}

export async function loadOrders(context: UiTriggerContext, filters: Record<string, string> = {}) {
  const response = await context.api("API-order-list", { query: { category: context.params.orderTab ?? "uncompleted", ...filters } });
  if (response.status !== 200) { context.update({ "orders.error": errorOf(response.body) }); return; }
  context.update({ orders: (response.body as { orders: unknown[] }).orders, "orders.loaded": true, "orders.error": "" });
}

// A message shown after navigating survives exactly one page entry.
export const flash = (message: string) => ({ flash: message, "flash.keep": true });
