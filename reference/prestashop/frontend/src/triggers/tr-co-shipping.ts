import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "co.shipping": field(context, "co.shipping") || "Delivery", "co.step": "payment" });
}
