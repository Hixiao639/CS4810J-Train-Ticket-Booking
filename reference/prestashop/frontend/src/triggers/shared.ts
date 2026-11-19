import type { UiTriggerContext } from "../ui-runtime";

export const field = (context: UiTriggerContext, name: string) => String(context.data[name] ?? "");
export const errorOf = (body: unknown) => String((body as { error?: string } | null)?.error ?? "The request could not be completed.");
export const ADDRESS_FIELDS = ["alias", "firstName", "lastName", "address", "postalCode", "city", "country", "phone"];
export const emptyAddress = Object.fromEntries(ADDRESS_FIELDS.map(key => [`af.${key}`, ""]));
export const addressBody = (context: UiTriggerContext) => Object.fromEntries(ADDRESS_FIELDS.map(key => [key, field(context, `af.${key}`)]));
export const addressValues = (address: Record<string, unknown>) => Object.fromEntries(ADDRESS_FIELDS.map(key => [`af.${key}`, String(address[key] ?? "")]));

export async function loadCart(context: UiTriggerContext) {
  const response = await context.api("API-cart-get");
  if (response.status === 200) context.update({ cart: (response.body as { cart: unknown }).cart });
}
export async function loadProducts(context: UiTriggerContext) {
  const response = await context.api("API-product-list");
  if (response.status === 200) context.update({ products: (response.body as { products: unknown[] }).products });
}
export async function loadAddresses(context: UiTriggerContext) {
  const response = await context.api("API-address-list");
  if (response.status === 200) context.update({ addresses: (response.body as { addresses: unknown[] }).addresses });
}
export async function loadWishlists(context: UiTriggerContext) {
  const response = await context.api("API-wishlist-list");
  if (response.status === 200) context.update({ wishlists: (response.body as { wishlists: unknown[] }).wishlists });
}
export const confirmed = (message: string) => window.confirm(message);
