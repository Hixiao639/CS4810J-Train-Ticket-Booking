import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion, field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!context.data.user) { context.navigate("login"); return; }
  const response = await context.api("API-answer-create", { params: { id: context.params.questionId }, body: { body: field(context, "answer.draft") } });
  if (response.status !== 201) { context.update({ "answer.error": errorsOf(response.body).form ?? "" }); return; }
  context.update({ "answer.draft": "", "answer.error": "" });
  await loadQuestion(context);
}
