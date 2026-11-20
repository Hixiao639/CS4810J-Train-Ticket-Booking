import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "profileEdit.for": "" });
  context.navigate("user", { userId: context.params.userId });
}
