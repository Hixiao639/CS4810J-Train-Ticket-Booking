import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const open = context.data["filter.panel"] !== true;
  context.update({ "filter.panel": open, "filter.dialog": false, "filter.session": Number(context.data["filter.session"] ?? 0) + 1 });
}
