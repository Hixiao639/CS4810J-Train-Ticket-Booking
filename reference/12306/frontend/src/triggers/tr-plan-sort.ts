import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const key = String(context.input.value ?? "");
  const ascending = !(context.data["plans.key"] === key && context.data["plans.dir"] === "asc");
  context.update({ "plans.key": key, "plans.dir": ascending ? "asc" : "desc" });
}
