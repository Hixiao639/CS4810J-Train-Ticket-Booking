import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, addressBody, loadAddresses } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const form = field(context, "co.form");
  const response = form === "new" ? await context.api("API-address-create", { body: addressBody(context) }) : await context.api("API-address-update", { params: { id: form }, body: addressBody(context) });
  if (response.status !== 200 && response.status !== 201) { context.update({ "co.error": errorOf(response.body) }); return; }
  context.update({ "co.form": "", "co.error": "" });
  await loadAddresses(context);
}
