import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, loadItems, FORM_KEYS } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const kind = context.params.kind;
  const body: Record<string, unknown> = Object.fromEntries(FORM_KEYS.filter(key => !key.startsWith("vat")).map(key => [key, context.data[`form.${key}`]]));
  if (context.data["form.vat"] === true) body.vat = { address: field(context, "form.vatAddress"), phone: field(context, "form.vatPhone"), bank: field(context, "form.vatBank"), account: field(context, "form.vatAccount") };
  const id = field(context, "form.id");
  const response = context.data["form.mode"] === "edit"
    ? await context.api("API-info-update", { params: { kind, id }, body })
    : await context.api("API-info-create", { params: { kind }, body });
  if (response.status !== 200 && response.status !== 201) { context.update({ "form.error": errorOf(response.body) }); return; }
  context.update({ "form.mode": "", "form.error": "" });
  await loadItems(context, kind);
}
