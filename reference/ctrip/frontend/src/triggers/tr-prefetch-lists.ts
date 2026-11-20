import type { UiTriggerContext } from "../ui-runtime";
import { prefetchLists } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await prefetchLists(context);
}
