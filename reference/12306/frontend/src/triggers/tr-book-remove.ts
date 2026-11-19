import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "book.selected": array<{ passport: string }>(context.data["book.selected"]).filter(item => item.passport !== String(context.input.value)) });
}
