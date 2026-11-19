import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!context.data.user) { context.update({ "signin.prompt": String(context.input.value ?? "") }); return; }
  if (context.trigger.source !== "UI-write-review") context.navigate("wishlists");
}
