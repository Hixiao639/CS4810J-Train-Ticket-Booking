import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const ids = array<string>(context.data["list.selected"]).map(Number);
  if (ids.length) context.update({ confirm: { ids, batch: true } });
}
