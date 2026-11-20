import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const id = context.params.shelfId;
  await loadForm(context, `shelf:${id}`, async () => {
    const response = await context.api("API-shelf-get", { params: { id } });
    if (response.status !== 200) return undefined;
    const shelf = (response.body as { shelf: Record<string, string> }).shelf;
    return { "form.name": shelf.name, "form.description": shelf.description, "form.tags": shelf.tags };
  });
}
