import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const [type, id] = String(context.input.value ?? "").split(":");
  const response = await context.api("API-revisions", { params: { type, id } });
  if (response.status === 200) context.update({ timeline: { label: `${type} ${id}`, revisions: (response.body as { revisions: unknown[] }).revisions } });
}
