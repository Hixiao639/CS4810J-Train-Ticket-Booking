import type { UiTriggerContext } from "../ui-runtime";
import { field, validateSearch } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ picker: "", "picker.query": "" });
  const problem = validateSearch(context);
  if (problem) { context.update({ "search.error": problem }); return; }
  context.update({ "search.error": "" });
  context.navigate("results", { fromCity: field(context, "search.from").trim(), toCity: field(context, "search.to").trim(), travelDate: field(context, "search.date").trim() });
}
