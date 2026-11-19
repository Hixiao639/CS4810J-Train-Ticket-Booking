import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ layout: context.data.layout === "list" ? "grid" : "list" });
}
