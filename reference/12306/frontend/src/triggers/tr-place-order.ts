import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const train = context.data.train as { seats: Record<string, [number, number | "Enough"]> } | null;
  const selected = array<{ seat: string }>(context.data["book.selected"]);
  if (!train) return;
  if (!selected.length) { context.update({ "book.error": "Please select at least one passenger." }); return; }
  if (selected.some(item => !train.seats[item.seat] || train.seats[item.seat][1] === 0)) { context.update({ "book.error": "Sorry, there are no tickets available for the selected ticket class." }); return; }
  context.update({ "book.error": "", "book.confirm": true });
}
