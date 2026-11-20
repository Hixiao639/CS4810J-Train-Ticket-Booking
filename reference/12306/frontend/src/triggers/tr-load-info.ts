import type { UiTriggerContext } from "../ui-runtime";
import { requireUser, loadProfile } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "info.editing": "", "info.errors": {} });
  if (!(await requireUser(context))) return;
  await loadProfile(context);
}
