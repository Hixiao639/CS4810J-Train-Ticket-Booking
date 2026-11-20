import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const id = context.params.questionId;
  if (context.data["qedit.for"] !== id) {
    const response = await context.api("API-question-get", { params: { id } });
    if (response.status === 200) {
      const question = (response.body as { question: { title: string; body: string; tags: string[] } }).question;
      context.update({ "qedit.for": id, "qedit.title": question.title, "qedit.body": question.body, "qedit.tags": question.tags.join(","), "qedit.summary": "" });
    }
  }
  const revisions = await context.api("API-revisions", { params: { type: "question", id } });
  if (revisions.status === 200) context.update({ "qedit.revisions": (revisions.body as { revisions: unknown[] }).revisions });
}
