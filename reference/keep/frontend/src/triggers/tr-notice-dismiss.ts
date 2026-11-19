import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "notice.text": "", "notice.kind": "", "notice.note": "" });
}
