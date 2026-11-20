import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ added: null });
  if (context.trigger.source === "UI-added-checkout") context.navigate("cart");
}
