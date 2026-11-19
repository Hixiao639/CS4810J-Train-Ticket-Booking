import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (context.data["flash.keep"] === true) context.update({ "flash.keep": false });
  else context.update({ flash: "" });
  await loadSession(context);
}
