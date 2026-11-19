import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const ids = array<{ id: number; holder: boolean }>(context.data.passengers).filter(item => !item.holder).map(item => String(item.id));
  context.update({ "pax.selected": context.input.checked ? ids : [] });
}
