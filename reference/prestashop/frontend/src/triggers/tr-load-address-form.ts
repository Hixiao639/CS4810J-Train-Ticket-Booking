import type { UiTriggerContext } from "../ui-runtime";
import { field, emptyAddress, addressValues, loadAddresses } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "af.error": "" });
  const id = context.params.addressId ?? "";
  if (field(context, "af.id") === id && (id || context.data["af.ready"] === true)) return;
  if (!id) { context.update({ ...emptyAddress, "af.id": "", "af.ready": true }); return; }
  await loadAddresses(context);
  const address = (context.data.addresses as Record<string, unknown>[] | undefined)?.find(item => String(item.id) === id);
  if (address) context.update({ ...addressValues(address), "af.id": id });
}
