import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!field(context, "co.address")) { context.update({ "co.error": "Please select a delivery address." }); return; }
  context.update({ "co.step": "shipping", "co.error": "" });
}
