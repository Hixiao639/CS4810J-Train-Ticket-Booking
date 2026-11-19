import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "answerEdit.id": "", "answerEdit.error": "" });
}
