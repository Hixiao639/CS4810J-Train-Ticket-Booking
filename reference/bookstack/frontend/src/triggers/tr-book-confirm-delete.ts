import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const book = context.data.book as { id: number } | null;
  if (!book) return;
  const response = await context.api("API-book-delete", { params: { id: String(book.id) } });
  if (response.status === 200) { context.update({ "confirm.open": false }); context.navigate("books"); }
}
