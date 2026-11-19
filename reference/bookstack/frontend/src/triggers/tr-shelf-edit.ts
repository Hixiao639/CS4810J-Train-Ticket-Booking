import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const shelf = context.data.shelf as { id: number; name: string; description: string; tags: string } | null;
  if (!shelf) return;
  context.update({ ...emptyForm, "form.id": `shelf:${shelf.id}`, "form.name": shelf.name, "form.description": shelf.description, "form.tags": shelf.tags });
  context.navigate("shelf-edit", { shelfId: String(shelf.id) });
}
