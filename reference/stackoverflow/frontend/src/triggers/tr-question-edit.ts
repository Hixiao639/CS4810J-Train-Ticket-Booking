import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const question = context.data.question as { id: number; title: string; body: string; tags: string[] } | null;
  if (!question) return;
  context.update({ "qedit.for": String(question.id), "qedit.title": question.title, "qedit.body": question.body, "qedit.tags": question.tags.join(","), "qedit.summary": "", "qedit.errors": {} });
  context.navigate("question-edit", { questionId: String(question.id) });
}
