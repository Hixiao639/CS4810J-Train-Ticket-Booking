import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const trip = String(context.input.value ?? "oneway");
  context.update({ "search.trip": trip, "calendar.target": "", ...(trip === "round" ? {} : { "search.return": "" }) });
}
