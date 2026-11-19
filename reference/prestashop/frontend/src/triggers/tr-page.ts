import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "listing.page": Math.max(1, Number(context.input.value) || 1) });
}
