import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "vouchers.tab": "Pending", vouchers: [] });
  const response = await context.api("API-vouchers");
  if (response.status === 200) context.update({ vouchers: (response.body as { vouchers: unknown[] }).vouchers });
}
