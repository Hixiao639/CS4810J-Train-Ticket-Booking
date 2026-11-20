import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "status.mode": String(context.input.value ?? "number"), "status.results": null });
}
