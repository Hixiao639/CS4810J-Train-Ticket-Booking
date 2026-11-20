import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "editor.palette": context.data["editor.palette"] !== true, "palette.note": "" });
}
