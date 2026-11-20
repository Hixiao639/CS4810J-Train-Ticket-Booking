import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (context.data["co.terms"] !== true) return;
  const response = await context.api("API-order-place", { body: { addressId: Number(field(context, "co.address")), invoiceAddressId: context.data["co.same"] === false && field(context, "co.invoice") ? Number(field(context, "co.invoice")) : null,
    payment: field(context, "co.payment"), carrier: field(context, "co.shipping") || "Delivery", terms: true } });
  if (response.status !== 201) { context.update({ "co.error": errorOf(response.body) }); return; }
  const order = (response.body as { order: { reference: string } }).order;
  context.update({ order });
  context.navigate("confirmation", { reference: order.reference });
}
