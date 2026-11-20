import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const name = String(context.input.value ?? "");
  const current = Array.isArray(context.data["noteLabels.selection"]) ? context.data["noteLabels.selection"] as string[] : [];
  const next = current.filter(label => label !== name);
  if (context.input.checked) next.push(name);
  context.update({ "noteLabels.selection": next });
}
