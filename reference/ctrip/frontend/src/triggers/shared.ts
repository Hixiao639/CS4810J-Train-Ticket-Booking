import type { UiTriggerContext } from "../ui-runtime";

export const field = (context: UiTriggerContext, name: string) => String(context.data[name] ?? "");
export const errorOf = (body: unknown) => String((body as { error?: string } | null)?.error ?? "The request could not be completed.");
export const array = <T,>(value: unknown) => (Array.isArray(value) ? value as T[] : []);

export async function loadSession(context: UiTriggerContext) {
  const response = await context.api("API-session-current");
  if (response.status === 200) context.update({ user: (response.body as { user: unknown }).user });
}

export async function loadFares(context: UiTriggerContext) {
  const response = await context.api("API-fares", { query: { origin: field(context, "search.origin"), destination: field(context, "search.destination") } });
  if (response.status === 200) context.update({ fares: (response.body as { fares: unknown }).fares });
}

// Runs the flight search from the form state; stays on the results page when already there.
export async function runSearch(context: UiTriggerContext) {
  context.update({ "city.target": "", "calendar.target": "", "search.error": "" });
  const response = await context.api("API-flight-search", { query: { origin: field(context, "search.origin"), destination: field(context, "search.destination"), date: field(context, "search.date") } });
  if (response.status !== 200) { context.update({ "search.error": errorOf(response.body) }); return; }
  context.update({ flights: (response.body as { flights: unknown[] }).flights, "fares.open": "", "monthly.open": false, "datebar.offset": 0 });
  await loadFares(context);
  if (window.location.pathname !== "/flights") context.navigate("results");
}

export async function loadItems(context: UiTriggerContext, kind: string, q = "") {
  const response = await context.api("API-info-list", { params: { kind }, query: q ? { q } : {} });
  if (response.status !== 200) return;
  const items = (response.body as { items: unknown[] }).items;
  context.update({ items, itemsKind: kind, ...(q ? {} : { cache: { ...(context.data.cache as Record<string, unknown> ?? {}), [kind]: items } }) });
}

// The four reusable lists are fetched on entering the personal center, so a list page renders its records at once.
export async function prefetchLists(context: UiTriggerContext) {
  const entries = await Promise.all(["travelers", "addresses", "contacts", "invoices"].map(async kind => {
    const response = await context.api("API-info-list", { params: { kind } });
    return [kind, response.status === 200 ? (response.body as { items: unknown[] }).items : []] as const;
  }));
  context.update({ cache: { ...(context.data.cache as Record<string, unknown> ?? {}), ...Object.fromEntries(entries) } });
}

export async function loadProfile(context: UiTriggerContext) {
  const response = await context.api("API-profile-get");
  if (response.status === 200) context.update({ profile: (response.body as { profile: unknown }).profile });
}

export async function loadOrder(context: UiTriggerContext, number: string) {
  const response = await context.api("API-order-get", { params: { number } });
  if (response.status === 200) context.update({ order: (response.body as { order: unknown }).order });
}

export async function loadStatusHistory(context: UiTriggerContext) {
  const response = await context.api("API-status-history");
  if (response.status === 200) context.update({ "status.history": (response.body as { history: unknown[] }).history });
}

export async function runStatus(context: UiTriggerContext, query: Record<string, string>) {
  const response = await context.api("API-status", { query });
  if (response.status !== 200) { context.update({ "status.results": null }); return; }
  context.update({ "status.results": (response.body as { results: unknown[] }).results });
  await loadStatusHistory(context);
}

// GB 11643 resident ID check, mirrored from the backend for immediate feedback.
export function validResidentId(value: string) {
  if (!/^\d{17}[\dXx]$/.test(value)) return false;
  const weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2];
  const sum = weights.reduce((total, weight, index) => total + weight * Number(value[index]), 0);
  return "10X98765432"[sum % 11] === value[17].toUpperCase();
}

export const FORM_KEYS = ["name", "idNumber", "city", "district", "street", "mobile", "email", "isDefault", "type", "taxpayerId", "vat", "vatAddress", "vatPhone", "vatBank", "vatAccount"];
export const emptyForm = Object.fromEntries(FORM_KEYS.map(key => [`form.${key}`, key === "isDefault" || key === "vat" ? false : key === "type" ? "Personal" : ""]));
