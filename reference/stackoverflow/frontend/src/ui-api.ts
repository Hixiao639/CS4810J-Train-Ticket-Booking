import type { UiApiRequest, UiApiResponse } from "./ui-runtime";
const catalog: Record<string, { method: string; path: string }> = {"API-session-current": {"method": "GET", "path": "/api/session"}, "API-session-login": {"method": "POST", "path": "/api/session"}, "API-session-logout": {"method": "DELETE", "path": "/api/session"}, "API-signup": {"method": "POST", "path": "/api/users"}, "API-question-list": {"method": "GET", "path": "/api/questions"}, "API-search": {"method": "GET", "path": "/api/search"}, "API-question-create": {"method": "POST", "path": "/api/questions"}, "API-question-get": {"method": "GET", "path": "/api/questions/:id"}, "API-question-update": {"method": "PUT", "path": "/api/questions/:id"}, "API-question-delete": {"method": "DELETE", "path": "/api/questions/:id"}, "API-revisions": {"method": "GET", "path": "/api/revisions/:type/:id"}, "API-answer-create": {"method": "POST", "path": "/api/questions/:id/answers"}, "API-answer-update": {"method": "PUT", "path": "/api/answers/:id"}, "API-answer-delete": {"method": "DELETE", "path": "/api/answers/:id"}, "API-answer-accept": {"method": "POST", "path": "/api/answers/:id/accept"}, "API-vote": {"method": "POST", "path": "/api/votes/:type/:id"}, "API-comment-vote": {"method": "POST", "path": "/api/comments/:id/vote"}, "API-comment-create": {"method": "POST", "path": "/api/comments"}, "API-comment-update": {"method": "PUT", "path": "/api/comments/:id"}, "API-comment-delete": {"method": "DELETE", "path": "/api/comments/:id"}, "API-tag-list": {"method": "GET", "path": "/api/tags"}, "API-tag-suggest": {"method": "GET", "path": "/api/tag-suggestions"}, "API-tag-get": {"method": "GET", "path": "/api/tags/:name"}, "API-tag-watch": {"method": "PUT", "path": "/api/tags/:name/watch"}, "API-sidebar": {"method": "GET", "path": "/api/sidebar"}, "API-filter-save": {"method": "POST", "path": "/api/filters"}, "API-user-list": {"method": "GET", "path": "/api/users"}, "API-user-get": {"method": "GET", "path": "/api/users/:id"}, "API-user-update": {"method": "PUT", "path": "/api/users/:id"}, "API-badge-list": {"method": "GET", "path": "/api/badges"}};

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
