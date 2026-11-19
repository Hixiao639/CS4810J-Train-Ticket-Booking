import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "datebar.offset": (Number(context.data["datebar.offset"]) || 0) + Number(context.input.value ?? 0) });
}
