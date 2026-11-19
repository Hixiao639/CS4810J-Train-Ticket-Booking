import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const current = Math.max(1, Number(field(context, "sel.quantity")) || 1);
  context.update({ "sel.quantity": String(context.trigger.source === "UI-qty-inc" ? current + 1 : Math.max(1, current - 1)) });
}
