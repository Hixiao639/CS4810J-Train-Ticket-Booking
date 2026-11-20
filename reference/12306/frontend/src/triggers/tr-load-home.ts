import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ picker: "", "picker.query": "", "search.error": "", banner: 1 });
}
