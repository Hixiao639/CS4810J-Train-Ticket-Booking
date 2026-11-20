import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.shelfId;
  context.update(emptyForm);
  context.navigate("shelf", { shelfId: id });
}
