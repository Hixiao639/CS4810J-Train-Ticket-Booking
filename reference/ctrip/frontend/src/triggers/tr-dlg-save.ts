import type { UiTriggerContext } from "../ui-runtime";
import { field, array, validResidentId } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const name = field(context, "dlg.name").trim(), id = field(context, "dlg.id").trim();
  const errors = { ...(context.data["booking.errors"] as Record<string, string> ?? {}) };
  if (!name) { context.update({ "booking.errors": { ...errors, dialog: "Enter a full name" } }); return; }
  if (!validResidentId(id)) { context.update({ "booking.errors": { ...errors, dialog: "Enter a valid ID number" } }); return; }
  delete errors.dialog;
  context.update({ "booking.added": [...array(context.data["booking.added"]), { name, id }], "booking.dialog": false, "booking.errors": errors });
}
