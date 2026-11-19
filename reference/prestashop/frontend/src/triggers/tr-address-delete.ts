import type { UiTriggerContext } from "../ui-runtime";
import { loadAddresses, confirmed } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!confirmed("Are you sure you want to delete this address?")) return;
  const response = await context.api("API-address-delete", { params: { id: String(context.input.value ?? "") } });
  if (response.status === 200) await loadAddresses(context);
}
