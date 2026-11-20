import type { UiTriggerContext } from "../ui-runtime";
import { field, array, loadPassengers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const batch = context.data["pax.dialog"] === "batch";
  const ids = batch ? array<string>(context.data["pax.selected"]) : [field(context, "pax.target")];
  const response = await context.api("API-passenger-delete", { body: { ids } });
  context.update({ "pax.dialog": "", "pax.selected": [] });
  if (response.status !== 200) return;
  context.update({ flash: batch ? "Passengers deleted successfully." : "Passenger deleted successfully." });
  await loadPassengers(context);
}
