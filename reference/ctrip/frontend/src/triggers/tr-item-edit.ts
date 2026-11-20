import type { UiTriggerContext } from "../ui-runtime";
import { array, emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const item = array<Record<string, unknown>>(context.data.items).find(entry => String(entry.id) === String(context.input.value));
  if (!item) return;
  context.update({ ...emptyForm, ...Object.fromEntries(Object.entries(item).map(([key, value]) => [`form.${key}`, value])), "form.mode": "edit", "form.id": String(item.id), "form.error": "" });
}
