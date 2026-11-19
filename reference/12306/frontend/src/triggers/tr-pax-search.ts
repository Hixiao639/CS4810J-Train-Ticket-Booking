import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "pax.query": field(context, "pax.search").trim() });
}
