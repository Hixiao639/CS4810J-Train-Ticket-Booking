import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.bookId;
  context.update(emptyForm);
  context.navigate("book", { bookId: id });
}
