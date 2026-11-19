import type { UiTriggerContext } from "../ui-runtime";
import { loadProfile } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "profile.editing": false, "profile.error": "" });
  await loadProfile(context);
}
