import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "settings.menu": false });
  const response = await context.api("API-get-settings");
  const saved = response.status === 200 ? (response.body as { settings: Record<string, boolean> }).settings : {};
  context.update({ "settings.open": true, "settings.draft": { ...saved }, "settings.session": Number(context.data["settings.session"] ?? 0) + 1 });
}
