import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const shelfId = context.params.shelfId;
  context.update(emptyForm);
  if (shelfId) context.navigate("shelf", { shelfId });
  else context.navigate("books");
}
