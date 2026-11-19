import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const draft = { ...(context.data["settings.draft"] as Record<string, boolean> ?? {}) };
  draft[String(context.input.value ?? "")] = context.input.checked === true;
  context.update({ "settings.draft": draft });
}
