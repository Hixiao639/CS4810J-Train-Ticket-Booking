import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const extras = { ...(context.data["booking.extras"] as Record<string, boolean> ?? {}) };
  extras[String(context.input.value ?? "")] = context.input.checked === true;
  context.update({ "booking.extras": extras });
}
