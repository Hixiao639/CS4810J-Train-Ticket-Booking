import type { UiTriggerContext } from "../ui-runtime";
import { loadAddresses } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "co.step": "", "co.address": "", "co.same": true, "co.invoice": "", "co.form": "", "co.shipping": "", "co.payment": "", "co.terms": false, "co.termsOpen": false, "co.error": "" });
  await loadAddresses(context);
}
