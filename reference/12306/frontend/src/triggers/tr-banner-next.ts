import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ banner: (Number(context.data.banner) || 1) % 3 + 1 });
}
