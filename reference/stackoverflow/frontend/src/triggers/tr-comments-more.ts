import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const expanded = Array.isArray(context.data["comments.expanded"]) ? context.data["comments.expanded"] as string[] : [];
  context.update({ "comments.expanded": [...expanded, String(context.input.value ?? "")] });
}
