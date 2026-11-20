import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const day = String(context.input.value ?? "");
  if (context.data["calendar.target"] === "return") { context.update({ "search.return": day, "calendar.target": "" }); return; }
  const back = field(context, "search.return");
  context.update({ "search.date": day, "calendar.target": "", ...(back && back < day ? { "search.return": "" } : {}) });
}
