import type { UiTriggerContext } from "../ui-runtime";
import { validResidentId } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const value = String(context.input.value ?? "").trim();
  const errors = { ...(context.data["booking.errors"] as Record<string, string> ?? {}) };
  if (value && !validResidentId(value)) errors.passenger = "Enter a valid ID number"; else delete errors.passenger;
  context.update({ "booking.errors": errors });
}
