import type { UiTriggerContext } from "../ui-runtime";
import { field, runStatus } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const mode = field(context, "status.mode") || "number";
  await runStatus(context, { mode, number: field(context, "status.number"), origin: field(context, "status.origin"), destination: field(context, "status.destination"), date: field(context, "status.date") });
}
