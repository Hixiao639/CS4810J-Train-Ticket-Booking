import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const keys: Record<string, [string, boolean | null]> = { "UI-reminders": ["booking.reminders", null], "UI-fee-details": ["booking.details", null], "UI-insurance-terms": ["booking.terms", true],
    "UI-insurance-close": ["booking.terms", false], "UI-add-passenger": ["booking.dialog", true], "UI-dlg-cancel": ["booking.dialog", false] };
  const [key, value] = keys[context.trigger.source];
  context.update({ [key]: value ?? context.data[key] !== true, ...(context.trigger.source === "UI-add-passenger" ? { "dlg.name": "", "dlg.id": "" } : {}) });
}
