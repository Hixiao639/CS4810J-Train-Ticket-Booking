import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "confirm.open": false, shelf: null });
  await loadSession(context);
  const response = await context.api("API-shelf-get", { params: { id: context.params.shelfId }, query: { record: "1" } });
  if (response.status === 200) context.update({ shelf: (response.body as { shelf: unknown }).shelf });
}
