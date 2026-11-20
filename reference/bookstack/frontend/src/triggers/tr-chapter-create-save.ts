import type { UiTriggerContext } from "../ui-runtime";
import { metadata, emptyForm, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.bookId;
  const { name, description } = metadata(context);
  const response = await context.api("API-chapter-create", { params: { id }, body: { name, description } });
  if (response.status !== 201) { context.update({ "form.error": errorOf(response.body) }); return; }
  context.update(emptyForm);
  context.navigate("book", { bookId: id });
}
