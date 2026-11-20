import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "mailbox.editing": context.trigger.source === "UI-mailbox-edit", "mailbox.email": "", "mailbox.password": "", "mailbox.error": "" });
}
