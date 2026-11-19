import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  const question = context.data.question as { comments: { id: number; body: string }[]; answers: { comments: { id: number; body: string }[] }[] } | null;
  const all = question ? [...question.comments, ...question.answers.flatMap(answer => answer.comments)] : [];
  const comment = all.find(item => String(item.id) === id);
  if (comment) context.update({ "commentEdit.id": id, "commentEdit.draft": comment.body });
}
