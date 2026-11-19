import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const question = context.data.question as { answers: { id: number; body: string }[] } | null;
  const answer = question?.answers.find(item => String(item.id) === String(context.input.value));
  if (answer) context.update({ "answerEdit.id": String(answer.id), "answerEdit.body": answer.body, "answerEdit.summary": "", "answerEdit.error": "" });
}
