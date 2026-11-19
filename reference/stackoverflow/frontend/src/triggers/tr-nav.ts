import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "feed.filter": null, "filter.panel": false, "profile.notice": "" });
  context.navigate(String(context.input.value ?? "home"));
}
