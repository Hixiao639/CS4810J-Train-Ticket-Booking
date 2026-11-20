import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const pageId = context.params.pageId;
  const response = await context.api("API-page-delete", { params: { id: pageId } });
  if (response.status !== 200) return;
  const bookId = String((response.body as { bookId: number }).bookId);
  context.update({ ...emptyForm, "confirm.open": false });
  context.navigate("book", { bookId });
}
