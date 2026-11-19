import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const item = String(context.input.item ?? "");
  const checked = context.input.checked === true;
  if (item === "inStock" || item === "onSale") { context.update({ [`filter.${item}`]: checked, "listing.page": 1 }); return; }
  const [key, value] = item.split(":");
  const current = Array.isArray(context.data[`filter.${key}`]) ? context.data[`filter.${key}`] as string[] : [];
  context.update({ [`filter.${key}`]: checked ? [...current.filter(entry => entry !== value), value] : current.filter(entry => entry !== value), "listing.page": 1 });
}
