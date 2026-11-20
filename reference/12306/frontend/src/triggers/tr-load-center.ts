import type { UiTriggerContext } from "../ui-runtime";
import { requireUser } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await requireUser(context);
}
