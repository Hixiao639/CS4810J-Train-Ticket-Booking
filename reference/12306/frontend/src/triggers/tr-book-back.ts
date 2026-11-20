import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const train = context.data.train as { fromCity: string; toCity: string; date: string } | null;
  if (train) context.navigate("results", { fromCity: train.fromCity, toCity: train.toCity, travelDate: train.date });
}
