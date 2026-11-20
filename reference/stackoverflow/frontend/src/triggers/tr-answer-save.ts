import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion, field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-answer-update", { params: { id: field(context, "answerEdit.id") }, body: { body: field(context, "answerEdit.body"), summary: field(context, "answerEdit.summary") } });
  if (response.status !== 200) { context.update({ "answerEdit.error": errorsOf(response.body).form ?? "" }); return; }
  context.update({ "answerEdit.id": "", "answerEdit.error": "" });
  await loadQuestion(context);
}
