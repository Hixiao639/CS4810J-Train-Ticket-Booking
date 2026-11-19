import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const book = context.data.book as { id: number; name: string; description: string; tags: string } | null;
  if (!book) return;
  context.update({ ...emptyForm, "form.id": `book:${book.id}`, "form.name": book.name, "form.description": book.description, "form.tags": book.tags });
  context.navigate("book-edit", { bookId: String(book.id) });
}
