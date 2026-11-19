import type { UiApiRequest, UiApiResponse } from "./ui-runtime";
const catalog: Record<string, { method: string; path: string }> = {"API-session-current": {"method": "GET", "path": "/api/session"}, "API-session-login": {"method": "POST", "path": "/api/session"}, "API-session-logout": {"method": "DELETE", "path": "/api/session"}, "API-register": {"method": "POST", "path": "/api/users"}, "API-recover": {"method": "POST", "path": "/api/recovery"}, "API-profile-get": {"method": "GET", "path": "/api/profile"}, "API-profile-update": {"method": "PUT", "path": "/api/profile"}, "API-profile-password": {"method": "POST", "path": "/api/profile/password"}, "API-profile-mailbox": {"method": "POST", "path": "/api/profile/mailbox"}, "API-profile-mobile": {"method": "POST", "path": "/api/profile/mobile"}, "API-passenger-list": {"method": "GET", "path": "/api/passengers"}, "API-passenger-create": {"method": "POST", "path": "/api/passengers"}, "API-passenger-delete": {"method": "POST", "path": "/api/passengers/delete"}, "API-train-search": {"method": "GET", "path": "/api/trains"}, "API-train-get": {"method": "GET", "path": "/api/trains/:id"}, "API-order-list": {"method": "GET", "path": "/api/orders"}, "API-order-create": {"method": "POST", "path": "/api/orders"}, "API-order-get": {"method": "GET", "path": "/api/orders/:id"}, "API-order-pay": {"method": "POST", "path": "/api/orders/:id/pay"}, "API-order-cancel": {"method": "POST", "path": "/api/orders/:id/cancel"}, "API-order-refund": {"method": "POST", "path": "/api/orders/:id/refund"}};

export async function callApi(apiId: string, request: UiApiRequest = {}): Promise<UiApiResponse> {
  const signature = catalog[apiId];
  if (!signature) throw new Error(`Unknown backend API: ${apiId}`);
  const path = signature.path.replace(/:([A-Za-z_][A-Za-z0-9_]*)/g, (_, key: string) => {
    if (request.params?.[key] == null) throw new Error(`Missing route parameter: ${key}`);
    return encodeURIComponent(String(request.params[key]));
  });
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(request.query ?? {})) {
    if (value == null) continue;
    for (const item of Array.isArray(value) ? value : [value]) url.searchParams.append(key, String(item));
  }
  const headers = new Headers(request.headers);
  headers.delete("cookie"); headers.delete("set-cookie");
  const init: RequestInit = { method: signature.method, credentials: request.credentials ?? "same-origin", headers };
  if (signature.method !== "GET") {
    headers.set("content-type", "application/json");
    init.body = JSON.stringify(request.body ?? {});
  }
  const response = await fetch(url, init);
  const body = response.status === 204 ? null : await response.json();
  return { status: response.status, body, headers: Object.fromEntries(response.headers.entries()) };
}
