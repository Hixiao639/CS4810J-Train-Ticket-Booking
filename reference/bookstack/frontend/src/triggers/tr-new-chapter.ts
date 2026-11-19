import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const book = context.data.book as { id: number } | null;
  if (!book) return;
  context.update(emptyForm);
  context.navigate("chapter-new", { bookId: String(book.id) });
}
