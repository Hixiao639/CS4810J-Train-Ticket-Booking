import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "settings.menu": context.data["settings.menu"] !== true, "menu.note": "", "palette.note": "" });
}
