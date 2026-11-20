import type { UiTriggerContext } from "../ui-runtime";
import { emptyAddress } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ ...emptyAddress, "co.form": "new", "af.error": "" });
}
