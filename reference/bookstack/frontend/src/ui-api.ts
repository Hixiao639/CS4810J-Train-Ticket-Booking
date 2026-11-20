import type { UiApiRequest, UiApiResponse } from "./ui-runtime";
const catalog: Record<string, { method: string; path: string }> = {"API-session-current": {"method": "GET", "path": "/api/session"}, "API-session-login": {"method": "POST", "path": "/api/session"}, "API-session-logout": {"method": "DELETE", "path": "/api/session"}, "API-dashboard": {"method": "GET", "path": "/api/dashboard"}, "API-favorite-list": {"method": "GET", "path": "/api/favorites"}, "API-favorite-set": {"method": "PUT", "path": "/api/favorites/:type/:id"}, "API-shelf-list": {"method": "GET", "path": "/api/shelves"}, "API-shelf-create": {"method": "POST", "path": "/api/shelves"}, "API-shelf-get": {"method": "GET", "path": "/api/shelves/:id"}, "API-shelf-update": {"method": "PATCH", "path": "/api/shelves/:id"}, "API-shelf-delete": {"method": "DELETE", "path": "/api/shelves/:id"}, "API-book-list": {"method": "GET", "path": "/api/books"}, "API-book-create": {"method": "POST", "path": "/api/books"}, "API-book-get": {"method": "GET", "path": "/api/books/:id"}, "API-book-update": {"method": "PATCH", "path": "/api/books/:id"}, "API-book-delete": {"method": "DELETE", "path": "/api/books/:id"}, "API-chapter-create": {"method": "POST", "path": "/api/books/:id/chapters"}, "API-chapter-get": {"method": "GET", "path": "/api/chapters/:id"}, "API-page-create": {"method": "POST", "path": "/api/books/:id/pages"}, "API-page-get": {"method": "GET", "path": "/api/pages/:id"}, "API-page-update": {"method": "PATCH", "path": "/api/pages/:id"}, "API-page-delete": {"method": "DELETE", "path": "/api/pages/:id"}};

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
