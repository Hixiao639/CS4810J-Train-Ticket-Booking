import type { UiTriggerContext } from "../ui-runtime";
import { loadProducts } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadProducts(context);
}
