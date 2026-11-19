import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const pageId = context.params.pageId;
  const bookId = context.params.bookId ?? field(context, "form.bookId");
  const draft = context.data["form.draft"] === true;
  context.update(emptyForm);
  if (pageId && !draft) context.navigate("page", { pageId });
  else context.navigate("book", { bookId });
}
