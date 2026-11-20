import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  context.update({ "fares.open": context.data["fares.open"] === id ? "" : id });
}
