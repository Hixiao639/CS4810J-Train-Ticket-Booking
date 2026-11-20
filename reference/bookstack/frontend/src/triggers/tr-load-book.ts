import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "confirm.open": false, book: null });
  await loadSession(context);
  const response = await context.api("API-book-get", { params: { id: context.params.bookId }, query: { record: "1" } });
  if (response.status === 200) context.update({ book: (response.body as { book: unknown }).book });
}
