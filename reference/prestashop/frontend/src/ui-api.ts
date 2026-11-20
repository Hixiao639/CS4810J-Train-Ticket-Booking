import type { UiApiRequest, UiApiResponse } from "./ui-runtime";
const catalog: Record<string, { method: string; path: string }> = {"API-session-current": {"method": "GET", "path": "/api/session"}, "API-session-login": {"method": "POST", "path": "/api/session"}, "API-session-logout": {"method": "DELETE", "path": "/api/session"}, "API-register": {"method": "POST", "path": "/api/customers"}, "API-customer-update": {"method": "PUT", "path": "/api/customers/me"}, "API-password-reset": {"method": "POST", "path": "/api/password-reset"}, "API-product-list": {"method": "GET", "path": "/api/products"}, "API-product-get": {"method": "GET", "path": "/api/products/:id"}, "API-search": {"method": "GET", "path": "/api/search"}, "API-cart-get": {"method": "GET", "path": "/api/cart"}, "API-cart-add": {"method": "POST", "path": "/api/cart/items"}, "API-cart-update": {"method": "PATCH", "path": "/api/cart/items/:id"}, "API-cart-remove": {"method": "DELETE", "path": "/api/cart/items/:id"}, "API-address-list": {"method": "GET", "path": "/api/addresses"}, "API-address-create": {"method": "POST", "path": "/api/addresses"}, "API-address-update": {"method": "PUT", "path": "/api/addresses/:id"}, "API-address-delete": {"method": "DELETE", "path": "/api/addresses/:id"}, "API-order-list": {"method": "GET", "path": "/api/orders"}, "API-order-place": {"method": "POST", "path": "/api/orders"}, "API-order-get": {"method": "GET", "path": "/api/orders/:reference"}, "API-order-reorder": {"method": "POST", "path": "/api/orders/:reference/reorder"}, "API-wishlist-list": {"method": "GET", "path": "/api/wishlists"}, "API-wishlist-create": {"method": "POST", "path": "/api/wishlists"}, "API-wishlist-get": {"method": "GET", "path": "/api/wishlists/:id"}, "API-wishlist-rename": {"method": "PUT", "path": "/api/wishlists/:id"}, "API-wishlist-delete": {"method": "DELETE", "path": "/api/wishlists/:id"}, "API-wishlist-remove-item": {"method": "DELETE", "path": "/api/wishlists/:id/products/:productId"}};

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
