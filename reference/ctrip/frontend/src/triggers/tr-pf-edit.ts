import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const profile = context.data.profile as Record<string, string> | null;
  if (!profile) return;
  context.update({ "profile.editing": true, "pf.nickname": profile.nickname, "pf.real": profile.realName, "pf.gender": profile.gender || "Male", "pf.birth": profile.birthDate, "profile.error": "" });
}
