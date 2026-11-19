import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, addressBody } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = field(context, "af.id");
  const response = id ? await context.api("API-address-update", { params: { id }, body: addressBody(context) }) : await context.api("API-address-create", { body: addressBody(context) });
  if (response.status !== 200 && response.status !== 201) { context.update({ "af.error": errorOf(response.body) }); return; }
  context.update({ "af.id": "", "af.ready": false });
  context.navigate("addresses");
}
