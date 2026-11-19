import type { UiTriggerContext } from "../ui-runtime";
import { field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-question-create", { body: { title: field(context, "ask.title"), body: field(context, "ask.body"), tags: field(context, "ask.tags") } });
  if (response.status !== 201) { context.update({ "ask.errors": errorsOf(response.body) }); return; }
  const id = String((response.body as { question: { id: number } }).question.id);
  context.update({ "ask.errors": {} });
  context.navigate("question", { questionId: id });
}
