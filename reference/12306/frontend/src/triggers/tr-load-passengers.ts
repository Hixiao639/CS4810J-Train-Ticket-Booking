import type { UiTriggerContext } from "../ui-runtime";
import { requireUser, loadPassengers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "pax.dialog": "", "pax.selected": [], "pax.query": "", "pax.search": "", "pax.error": "" });
  if (!(await requireUser(context))) return;
  await loadPassengers(context);
}
