import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const trainId = String(context.input.value ?? "");
  if (!context.data.user) { context.update({ "quick.open": true, "quick.train": trainId, "quick.error": "" }); return; }
  // Clear the previous booking before entering, so the first paint never shows stale selections.
  context.update({ train: null, "book.selected": [], "book.error": "", "book.confirm": false });
  context.navigate("booking", { trainId });
}
