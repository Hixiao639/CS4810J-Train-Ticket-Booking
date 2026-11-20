import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-password-reset", { body: { email: field(context, "recovery.email") } });
  context.update({ "recovery.message": response.status === 200 ? String((response.body as { message: string }).message) : errorOf(response.body) });
}
