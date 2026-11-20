import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "status.origin": field(context, "status.destination"), "status.destination": field(context, "status.origin") });
}
