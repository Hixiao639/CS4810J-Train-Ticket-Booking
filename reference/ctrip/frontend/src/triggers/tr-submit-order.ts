import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const flight = context.data.flight as { id: number } | null;
  if (!flight) return;
  const frequent = array<{ id: number; name: string; idNumber: string }>(context.data.frequent).filter(item => array<string>(context.data["booking.selected"]).includes(String(item.id)));
  const passengers = [...frequent.map(item => ({ name: item.name, id: item.idNumber })), ...array<{ name: string; id: string }>(context.data["booking.added"])];
  const typedName = field(context, "pax.name").trim(), typedId = field(context, "pax.id").trim();
  if (typedName || typedId || !passengers.length) passengers.push({ name: typedName, id: typedId });
  const extras = Object.entries(context.data["booking.extras"] as Record<string, boolean> ?? {}).filter(([, on]) => on).map(([key]) => key);
  const response = await context.api("API-order-create", { body: { flightId: flight.id, passengers, contact: field(context, "contact"), agree: context.data["booking.agree"] === true, extras, clientNow: Date.now() } });
  if (response.status !== 201) {
    const message = errorOf(response.body);
    const key = /full name|ID number/.test(message) ? "passenger" : /mobile/.test(message) ? "contact" : "form";
    context.update({ "booking.errors": { [key]: message } });
    return;
  }
  context.navigate("payment", { orderNumber: (response.body as { order: { number: string } }).order.number });
}
