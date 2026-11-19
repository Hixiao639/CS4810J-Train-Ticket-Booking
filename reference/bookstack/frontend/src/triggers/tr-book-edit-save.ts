import type { UiTriggerContext } from "../ui-runtime";
import { metadata, emptyForm, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.bookId;
  const response = await context.api("API-book-update", { params: { id }, body: metadata(context) });
  if (response.status !== 200) { context.update({ "form.error": errorOf(response.body) }); return; }
  context.update(emptyForm);
  context.navigate("book", { bookId: id });
}
