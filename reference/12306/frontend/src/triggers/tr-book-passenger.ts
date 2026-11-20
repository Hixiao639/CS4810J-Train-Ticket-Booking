import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const passport = String(context.input.value ?? "");
  const selected = array<{ passport: string; seat: string; type: string }>(context.data["book.selected"]).filter(item => item.passport !== passport);
  context.update({ "book.selected": context.input.checked ? [...selected, { passport, seat: "Business-class seat", type: "Adult" }] : selected, "book.error": "" });
}
