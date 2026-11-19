import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const response = await context.api("API-book-list");
  if (response.status === 200) context.update({ books: (response.body as { books: unknown[] }).books });
}
