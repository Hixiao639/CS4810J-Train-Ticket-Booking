import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "editor.pinned": context.data["editor.pinned"] !== true });
}
