import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadQuestion } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.open": false, question: null, confirm: null, timeline: null, "answerEdit.id": "", "comment.target": "", "commentEdit.id": "", "reply.target": "", "answer.error": "", "comments.expanded": [] });
  await Promise.all([loadSession(context), loadQuestion(context, true)]);
}
