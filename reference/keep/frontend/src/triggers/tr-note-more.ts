import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  context.update({ "menu.note": context.data["menu.note"] === id ? "" : id, "palette.note": "" });
}
