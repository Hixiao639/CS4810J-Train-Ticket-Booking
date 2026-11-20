import type { UiTriggerContext } from "../ui-runtime";

export async function loadSession(context: UiTriggerContext) {
  const response = await context.api("API-session-current");
  if (response.status === 200) context.update({ user: (response.body as { user: unknown }).user });
}

export const field = (context: UiTriggerContext, name: string) => String(context.data[name] ?? "");
export const metadata = (context: UiTriggerContext) => ({
  name: field(context, "form.name"), description: field(context, "form.description"), tags: field(context, "form.tags"),
});
export const emptyForm = { "form.id": "", "form.name": "", "form.description": "", "form.tags": "", "form.title": "", "form.body": "", "form.draft": false, "form.error": "" };
export const errorOf = (body: unknown) => String((body as { error?: string } | null)?.error ?? "The request could not be completed.");

// Edit pages load their record only when the form does not already hold it, so a late
// response never overwrites what the user has typed.
export async function loadForm(context: UiTriggerContext, key: string, load: () => Promise<Record<string, unknown> | undefined>) {
  if (context.data["form.id"] === key) return;
  const before = { ...context.data };
  const values = await load();
  if (!values) return;
  const patch: Record<string, unknown> = { "form.id": key };
  for (const [name, value] of Object.entries(values)) if (context.data[name] === before[name]) patch[name] = value;
  context.update(patch);
}
