import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ ...emptyForm, "form.mode": "add", "form.id": "", "form.error": "" });
}
