import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!context.data.user) { context.navigate("login"); return; }
  const response = await context.api("API-comment-vote", { params: { id: String(context.input.value ?? "") } });
  if (response.status === 200) await loadQuestion(context);
}
