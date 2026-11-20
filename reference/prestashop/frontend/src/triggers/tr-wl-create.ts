import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "wl.dialog": "create", "wl.name": "", "wl.editId": "" });
}
