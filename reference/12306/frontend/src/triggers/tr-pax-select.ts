import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  const selected = array<string>(context.data["pax.selected"]).filter(value => value !== id);
  context.update({ "pax.selected": context.input.checked ? [...selected, id] : selected });
}
