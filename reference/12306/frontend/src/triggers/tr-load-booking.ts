import type { UiTriggerContext } from "../ui-runtime";
import { requireUser, loadPassengers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ train: null, "book.selected": [], "book.error": "", "book.confirm": false });
  if (!(await requireUser(context))) return;
  const [train] = await Promise.all([context.api("API-train-get", { params: { id: context.params.trainId } }), loadPassengers(context)]);
  if (train.status === 200) context.update({ train: (train.body as { train: unknown }).train });
}
