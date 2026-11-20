import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion, field, postRef } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-comment-create", { body: { ...postRef(field(context, "comment.target")), body: field(context, "comment.draft") } });
  if (response.status !== 201) return;
  context.update({ "comment.target": "", "comment.draft": "" });
  await loadQuestion(context);
}
