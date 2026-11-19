import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ product: null, "product.error": "", "product.zoom": false, "product.tab": "Description", "sel.image": "Front", "sel.quantity": "1" });
  const response = await context.api("API-product-get", { params: { id: context.params.productId } });
  if (response.status !== 200) return;
  const product = (response.body as { product: { id: number; name: string; combinations: { size: string; color: string }[] } }).product;
  const recent = (Array.isArray(context.data.recent) ? context.data.recent as { id: number; name: string }[] : []).filter(item => item.id !== product.id);
  context.update({ product, "sel.size": product.combinations[0].size, "sel.color": product.combinations[0].color, recent: [{ id: product.id, name: product.name }, ...recent].slice(0, 8) });
}
