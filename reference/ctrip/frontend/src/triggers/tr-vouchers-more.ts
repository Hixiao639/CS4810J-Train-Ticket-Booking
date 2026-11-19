import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-vouchers", { query: { range: "year" } });
  if (response.status === 200) context.update({ vouchers: (response.body as { vouchers: unknown[] }).vouchers });
}
