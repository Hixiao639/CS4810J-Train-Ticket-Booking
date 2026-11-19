// Template-owned JSON request helper; cookies are sent with every same-origin request.
export type Result<T = any> = { ok: boolean; status: number; data: T; error: string };

export async function request<T = any>(method: string, path: string, body?: unknown): Promise<Result<T>> {
  const response = await fetch(path, {
    method, credentials: "same-origin",
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data: any = null;
  try { data = await response.json(); } catch { data = null; }
  return { ok: response.ok, status: response.status, data, error: (data && typeof data.error === "string") ? data.error : "" };
}
export const get = <T = any>(path: string) => request<T>("GET", path);
export const post = <T = any>(path: string, body: unknown = {}) => request<T>("POST", path, body);
export const put = <T = any>(path: string, body: unknown = {}) => request<T>("PUT", path, body);
export const patch = <T = any>(path: string, body: unknown = {}) => request<T>("PATCH", path, body);
export const del = <T = any>(path: string, body?: unknown) => request<T>("DELETE", path, body);
