import type { UiApiRequest, UiApiResponse } from "./ui-runtime";
const catalog: Record<string, { method: string; path: string }> = {"API-list-notes": {"method": "GET", "path": "/api/notes"}, "API-create-note": {"method": "POST", "path": "/api/notes"}, "API-update-note": {"method": "PATCH", "path": "/api/notes/:id"}, "API-empty-trash": {"method": "DELETE", "path": "/api/trash"}, "API-list-labels": {"method": "GET", "path": "/api/labels"}, "API-create-label": {"method": "POST", "path": "/api/labels"}, "API-rename-label": {"method": "PATCH", "path": "/api/labels/:id"}, "API-delete-label": {"method": "DELETE", "path": "/api/labels/:id"}, "API-get-settings": {"method": "GET", "path": "/api/settings"}, "API-save-settings": {"method": "PUT", "path": "/api/settings"}};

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
