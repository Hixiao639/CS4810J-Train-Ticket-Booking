import type { UiTriggerContext } from "../ui-runtime";
import { loadItems } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const confirm = context.data.confirm as { ids: number[] } | null;
  if (!confirm) return;
  const response = await context.api("API-info-delete", { params: { kind: context.params.kind }, body: { ids: confirm.ids } });
  context.update({ confirm: null, "list.selected": [] });
  if (response.status === 200) await loadItems(context, context.params.kind);
}
