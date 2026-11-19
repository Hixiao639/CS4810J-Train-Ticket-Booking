import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, loadPassengers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const body: Record<string, string> = Object.fromEntries(["nationality", "name", "passport", "expiration", "birth", "gender", "email", "mobile"].map(key => [key, field(context, `paxf.${key}`)]));
  body.passengerType = field(context, "paxf.type") || "Adult";
  const response = await context.api("API-passenger-create", { body });
  if (response.status !== 201) { context.update({ "pax.error": errorOf(response.body), flash: "" }); return; }
  context.update({ "pax.dialog": "", "pax.error": "", flash: "Passenger added successfully." });
  await loadPassengers(context);
}
