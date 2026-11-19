import type { UiTriggerContext } from "../ui-runtime";
import { requireUser, loadProfile } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "mailbox.editing": false, "mailbox.error": "", "mobile.error": "", "mobile.new": "", "mobile.password": "" });
  if (!(await requireUser(context))) return;
  await loadProfile(context);
}
