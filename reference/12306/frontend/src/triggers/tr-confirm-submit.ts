import type { UiTriggerContext } from "../ui-runtime";
import { errorOf, array, flash } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const train = context.data.train as { id: number } | null;
  const passengers = array<{ name: string; passport: string }>(context.data.passengers);
  if (!train) return;
  const selected = array<{ passport: string; seat: string; type: string }>(context.data["book.selected"]).map(item => ({ ...item, name: passengers.find(entry => entry.passport === item.passport)?.name ?? "" }));
  const response = await context.api("API-order-create", { body: { trainId: train.id, passengers: selected } });
  if (response.status !== 201) { context.update({ "book.confirm": false, "book.error": errorOf(response.body) }); return; }
  context.update({ "book.confirm": false, "book.selected": [], train: null, order: null, ...flash("Order submitted successfully.") });
  context.navigate("payment", { orderId: String((response.body as { order: { id: number } }).order.id) });
}
