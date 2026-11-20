import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const profile = context.data.profile as { email: string; gender: string; passengerType: string } | null;
  if (!profile) return;
  context.update({ "info.editing": String(context.input.value ?? ""), "info.errors": {}, "info.email": profile.email, "info.gender": profile.gender, "info.type": profile.passengerType, "info.password": "" });
}
