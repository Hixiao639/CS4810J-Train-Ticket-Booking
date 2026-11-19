import type { UiTriggerContext } from "../ui-runtime";
import { addressValues } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const addresses = Array.isArray(context.data.addresses) ? context.data.addresses as Record<string, unknown>[] : [];
  const address = addresses.find(item => String(item.id) === String(context.input.value));
  if (address) context.update({ ...addressValues(address), "co.form": String(address.id) });
}
