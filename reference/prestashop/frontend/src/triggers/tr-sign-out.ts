import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  await context.api("API-session-logout");
  context.update({ user: null, "info.email": "", "info.current": "", "info.next": "" });
  context.navigate("home");
}
