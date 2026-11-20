import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (context.trigger.source === "UI-pax-delete") context.update({ "pax.dialog": "delete", "pax.target": String(context.input.value ?? "") });
  else if (array(context.data["pax.selected"]).length) context.update({ "pax.dialog": "batch" });
}
