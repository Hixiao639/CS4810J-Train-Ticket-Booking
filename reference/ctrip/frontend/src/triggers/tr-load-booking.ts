import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ flight: null, frequent: [], "booking.selected": [], "booking.added": [], "booking.extras": {}, "booking.errors": {}, "booking.reminders": false,
    "booking.details": false, "booking.terms": false, "booking.dialog": false, "pax.name": "", "pax.id": "", pickup: "" });
  await loadSession(context);
  const user = context.data.user as { mobile: string | null } | null;
  const [flight, frequent] = await Promise.all([context.api("API-flight-get", { params: { id: context.params.flightId } }), user ? context.api("API-info-list", { params: { kind: "travelers" } }) : Promise.resolve(null)]);
  if (flight.status !== 200) return;
  context.update({ contact: user?.mobile ?? "", frequent: frequent && frequent.status === 200 ? (frequent.body as { items: unknown[] }).items : [], flight: (flight.body as { flight: unknown }).flight });
}
