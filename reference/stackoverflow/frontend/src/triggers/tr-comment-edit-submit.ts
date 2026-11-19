import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-comment-update", { params: { id: field(context, "commentEdit.id") }, body: { body: field(context, "commentEdit.draft") } });
  if (response.status !== 200) return;
  context.update({ "commentEdit.id": "", "commentEdit.draft": "" });
  await loadQuestion(context);
}
