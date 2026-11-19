import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const id = context.params.bookId;
  await loadForm(context, `book:${id}`, async () => {
    const response = await context.api("API-book-get", { params: { id } });
    if (response.status !== 200) return undefined;
    const book = (response.body as { book: Record<string, string> }).book;
    return { "form.name": book.name, "form.description": book.description, "form.tags": book.tags };
  });
}
