import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-save-settings", { body: context.data["settings.draft"] as Record<string, unknown> ?? {} });
  if (response.status === 200) context.update({ "settings.open": false });
}
