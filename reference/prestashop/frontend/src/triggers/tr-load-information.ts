import type { UiTriggerContext } from "../ui-runtime";

// Prefill the email only while the field is still empty: mount triggers run after the
// shared session load, by which time the user may already have typed into the form.
export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "info.notice": "", "info.error": "" });
  const session = await context.api("API-session-current");
  const current = (session.body as { user: { email: string } | null }).user;
  if (!String(context.data["info.email"] ?? "")) context.update({ "info.email": current?.email ?? "" });
}
