import type { UiTriggerContext } from "../ui-runtime";
import { field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.questionId;
  const response = await context.api("API-question-update", { params: { id }, body: { title: field(context, "qedit.title"), body: field(context, "qedit.body"), tags: field(context, "qedit.tags"), summary: field(context, "qedit.summary") } });
  if (response.status !== 200) { context.update({ "qedit.errors": errorsOf(response.body) }); return; }
  context.update({ "qedit.for": "", "qedit.errors": {} });
  context.navigate("question", { questionId: id });
}
