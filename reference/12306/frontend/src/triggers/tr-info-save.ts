import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const section = String(context.input.value ?? "");
  const body = section === "essential" ? { section, gender: field(context, "info.gender"), password: field(context, "info.password") }
    : section === "contact" ? { section, email: field(context, "info.email") } : { section, passengerType: field(context, "info.type") };
  const response = await context.api("API-profile-update", { body });
  if (response.status !== 200) { context.update({ "info.errors": { [section]: errorOf(response.body) } }); return; }
  context.update({ profile: (response.body as { profile: unknown }).profile, "info.editing": "", "info.errors": {} });
}
