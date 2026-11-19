import type { UiApiRequest, UiApiResponse } from "./ui-runtime";
const catalog: Record<string, { method: string; path: string }> = {"API-session-current": {"method": "GET", "path": "/api/session"}, "API-session-login": {"method": "POST", "path": "/api/session"}, "API-session-logout": {"method": "DELETE", "path": "/api/session"}, "API-send-code": {"method": "POST", "path": "/api/codes"}, "API-sms-login": {"method": "POST", "path": "/api/session/sms"}, "API-registration-verify": {"method": "POST", "path": "/api/registrations/verify"}, "API-register": {"method": "POST", "path": "/api/registrations"}, "API-flight-search": {"method": "GET", "path": "/api/flights"}, "API-fares": {"method": "GET", "path": "/api/flights/fares"}, "API-flight-get": {"method": "GET", "path": "/api/flights/:id"}, "API-order-create": {"method": "POST", "path": "/api/orders"}, "API-order-list": {"method": "GET", "path": "/api/orders"}, "API-order-get": {"method": "GET", "path": "/api/orders/:number"}, "API-order-pay": {"method": "POST", "path": "/api/orders/:number/pay"}, "API-order-cancel": {"method": "POST", "path": "/api/orders/:number/cancel"}, "API-info-list": {"method": "GET", "path": "/api/info/:kind"}, "API-info-create": {"method": "POST", "path": "/api/info/:kind"}, "API-info-update": {"method": "PUT", "path": "/api/info/:kind/:id"}, "API-info-delete": {"method": "POST", "path": "/api/info/:kind/delete"}, "API-profile-get": {"method": "GET", "path": "/api/profile"}, "API-profile-update": {"method": "PUT", "path": "/api/profile"}, "API-password-change": {"method": "POST", "path": "/api/profile/password"}, "API-phone-verify": {"method": "POST", "path": "/api/profile/phone/verify"}, "API-email-code": {"method": "POST", "path": "/api/profile/email/code"}, "API-email-verify": {"method": "POST", "path": "/api/profile/email/verify"}, "API-status": {"method": "GET", "path": "/api/status"}, "API-status-history": {"method": "GET", "path": "/api/status/history"}, "API-status-history-clear": {"method": "DELETE", "path": "/api/status/history"}, "API-vouchers": {"method": "GET", "path": "/api/vouchers"}};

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
