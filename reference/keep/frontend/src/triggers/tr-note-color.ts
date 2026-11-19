import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  context.update({ "palette.note": context.data["palette.note"] === id ? "" : id, "menu.note": "" });
}
