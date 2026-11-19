import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const value = String(context.input.value ?? "");
  context.update({ "nav.menu": context.data["nav.menu"] === value ? "" : value });
}
