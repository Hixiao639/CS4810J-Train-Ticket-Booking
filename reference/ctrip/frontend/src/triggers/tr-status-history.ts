import type { UiTriggerContext } from "../ui-runtime";
import { array, runStatus } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const entry = array<{ label: string; query: Record<string, string> }>(context.data["status.history"]).find(item => item.label === String(context.input.value));
  if (!entry) return;
  const query = entry.query;
  context.update({ "status.mode": query.mode, "status.number": query.number ?? "", "status.origin": query.origin ?? "", "status.destination": query.destination ?? "", "status.date": query.date ?? "" });
  await runStatus(context, query);
}
