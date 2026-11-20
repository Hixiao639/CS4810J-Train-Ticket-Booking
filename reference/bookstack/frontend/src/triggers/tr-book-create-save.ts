import type { UiTriggerContext } from "../ui-runtime";
import { metadata, emptyForm, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const shelfId = context.params.shelfId;
  const response = await context.api("API-book-create", { body: { ...metadata(context), shelfId: shelfId ?? null } });
  if (response.status !== 201) { context.update({ "form.error": errorOf(response.body) }); return; }
  const book = (response.body as { book: { id: number } }).book;
  context.update(emptyForm);
  context.navigate("book", { bookId: String(book.id) });
}
