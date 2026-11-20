import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-comment-create", { body: { parentId: Number(field(context, "reply.target")), body: field(context, "reply.draft") } });
  if (response.status !== 201) return;
  context.update({ "reply.target": "", "reply.draft": "" });
  await loadQuestion(context);
}
