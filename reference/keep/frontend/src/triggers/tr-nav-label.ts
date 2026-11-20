import type { UiTriggerContext } from "../ui-runtime";
import { closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.text": "", "search.label": "", "search.focused": false, ...closePopovers });
  context.navigate("label", { labelName: String(context.input.value ?? "") });
}
