import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.questionId;
  context.update({ "qedit.for": "" });
  context.navigate("question", { questionId: id });
}
