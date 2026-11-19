import type { UiTriggerContext } from "../ui-runtime";
import { addressValues } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const addresses = Array.isArray(context.data.addresses) ? context.data.addresses as Record<string, unknown>[] : [];
  const address = addresses.find(item => String(item.id) === String(context.input.value));
  if (!address) return;
  context.update({ ...addressValues(address), "af.id": String(address.id), "af.error": "" });
  context.navigate("address-edit", { addressId: String(address.id) });
}
