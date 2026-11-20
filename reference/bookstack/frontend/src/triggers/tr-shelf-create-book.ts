import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const shelf = context.data.shelf as { id: number } | null;
  if (!shelf) return;
  context.update(emptyForm);
  context.navigate("shelf-book-new", { shelfId: String(shelf.id) });
}
