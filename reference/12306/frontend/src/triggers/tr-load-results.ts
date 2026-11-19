import type { UiTriggerContext } from "../ui-runtime";
import { errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const { fromCity, toCity, travelDate } = context.params;
  context.update({ picker: "", "picker.query": "", "search.error": "", "search.from": fromCity, "search.to": toCity, "search.date": travelDate, "results.loaded": false,
    "filter.type": "All", "filter.from": "All", "filter.to": "All", "filter.time": "00:00-24:00", "sort.key": "", "sort.dir": "", "plans.key": "", "plans.dir": "", "quick.open": false });
  const response = await context.api("API-train-search", { query: { from: fromCity, to: toCity, date: travelDate } });
  if (response.status !== 200) { context.update({ "search.error": errorOf(response.body), trains: [], plans: [], "results.loaded": true }); return; }
  const body = response.body as { trains: unknown[]; plans: unknown[] };
  context.update({ trains: body.trains, plans: body.plans, "results.loaded": true });
}
