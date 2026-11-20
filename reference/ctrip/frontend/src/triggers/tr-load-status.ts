import type { UiTriggerContext } from "../ui-runtime";
import { loadStatusHistory } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "status.mode": "number", "status.results": null, "status.number": "", "status.origin": "", "status.destination": "", "status.date": "" });
  await loadStatusHistory(context);
}
