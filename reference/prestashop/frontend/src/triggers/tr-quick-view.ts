import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const products = Array.isArray(context.data.products) ? context.data.products as { id: number }[] : [];
  context.update({ quickView: products.find(product => String(product.id) === String(context.input.value)) ?? null });
}
