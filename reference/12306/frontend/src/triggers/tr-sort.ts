import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const key = String(context.input.value ?? "");
  const ascending = !(context.data["sort.key"] === key && context.data["sort.dir"] === "asc");
  context.update({ "sort.key": key, "sort.dir": ascending ? "asc" : "desc" });
}
