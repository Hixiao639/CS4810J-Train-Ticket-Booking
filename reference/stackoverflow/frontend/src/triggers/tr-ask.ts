import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!context.data.user) { context.navigate("login"); return; }
  context.update({ "ask.title": "", "ask.body": "", "ask.tags": "", "ask.errors": {}, "ask.suggestions": [] });
  context.navigate("ask");
}
