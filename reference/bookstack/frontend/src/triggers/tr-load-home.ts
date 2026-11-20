import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-dashboard");
  if (response.status === 200) {
    const body = response.body as { user: unknown };
    context.update({ user: body.user, dashboard: body });
  }
}
