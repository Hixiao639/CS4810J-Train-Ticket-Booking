import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "labelManager.open": false, "labelManager.new": "", "labelManager.draft": "" });
}
