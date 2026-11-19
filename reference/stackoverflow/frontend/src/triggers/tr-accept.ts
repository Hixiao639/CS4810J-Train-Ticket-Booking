import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-answer-accept", { params: { id: String(context.input.value ?? "") } });
  if (response.status === 200) await loadQuestion(context);
}
