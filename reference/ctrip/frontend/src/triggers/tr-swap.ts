import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.origin": field(context, "search.destination"), "search.destination": field(context, "search.origin") });
}
