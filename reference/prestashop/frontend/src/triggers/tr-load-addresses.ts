import type { UiTriggerContext } from "../ui-runtime";
import { loadAddresses } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadAddresses(context);
}
