import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const key = context.trigger.source === "UI-book-seat" ? "seat" : "type";
  context.update({ "book.selected": array<Record<string, string>>(context.data["book.selected"]).map(item => item.passport === context.input.item ? { ...item, [key]: String(context.input.value ?? "") } : item) });
}
