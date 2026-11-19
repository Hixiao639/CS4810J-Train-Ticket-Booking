import type { UiTriggerContext } from "../ui-runtime";
import { closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ ...closePopovers, "labelManager.open": true, "labelManager.new": "", "labelManager.draft": "" });
}
