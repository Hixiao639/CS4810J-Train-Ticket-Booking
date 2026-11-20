import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const confirm = context.data.confirm as { type: string; id: string } | null;
  if (!confirm) return;
  const response = await context.api(confirm.type === "question" ? "API-question-delete" : "API-answer-delete", { params: { id: confirm.id } });
  context.update({ confirm: null });
  if (response.status !== 200) return;
  if (confirm.type === "question") context.navigate("home");
  else await loadQuestion(context);
}
