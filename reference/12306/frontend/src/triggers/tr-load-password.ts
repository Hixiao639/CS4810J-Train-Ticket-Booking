import type { UiTriggerContext } from "../ui-runtime";
import { requireUser } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "pw.error": "", "pw.current": "", "pw.new": "", "pw.confirm": "" });
  await requireUser(context);
}
