import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ confirm: { ids: [Number(context.input.value)], batch: false } });
}
