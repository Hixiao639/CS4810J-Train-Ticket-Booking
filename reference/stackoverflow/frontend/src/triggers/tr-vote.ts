import type { UiTriggerContext } from "../ui-runtime";
import { loadQuestion } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const [type, id, direction] = String(context.input.value ?? "").split(":");
  const response = await context.api("API-vote", { params: { type, id }, body: { direction } });
  if (response.status === 200) await loadQuestion(context);
}
