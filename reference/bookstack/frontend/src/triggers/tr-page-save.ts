import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm, errorOf, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const draft = context.trigger.source === "UI-page-save-draft";
  const body = { title: field(context, "form.title"), body: field(context, "form.body"), draft };
  const pageId = context.params.pageId;
  const bookId = context.params.bookId ?? field(context, "form.bookId");
  if (pageId) {
    const response = await context.api("API-page-update", { params: { id: pageId }, body });
    if (response.status !== 200) { context.update({ "form.error": errorOf(response.body) }); return; }
    context.update(emptyForm);
    if (draft) context.navigate("book", { bookId: field(context, "form.bookId") || bookId });
    else context.navigate("page", { pageId });
    return;
  }
  const chapterId = field(context, "form.chapterId");
  const response = await context.api("API-page-create", { params: { id: bookId }, body: { ...body, chapterId: chapterId || null } });
  if (response.status !== 201) { context.update({ "form.error": errorOf(response.body) }); return; }
  context.update(emptyForm);
  context.navigate("book", { bookId });
}
