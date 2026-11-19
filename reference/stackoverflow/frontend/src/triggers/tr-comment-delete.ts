import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-comment-delete", { params: { id: String(context.input.value ?? "") } });
  if (response.status === 200) await loadQuestion(context);
}
