import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!context.data.user) { context.navigate("login"); return; }
  context.update({ "reply.target": String(context.input.value ?? ""), "reply.draft": "" });
}
