import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "sidebar.expanded": context.data["sidebar.expanded"] === false });
}
