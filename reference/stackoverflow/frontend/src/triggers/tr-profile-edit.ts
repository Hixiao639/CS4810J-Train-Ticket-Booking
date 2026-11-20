import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const profile = context.data.profile as Record<string, string> & { id: number } | null;
  if (!profile) return;
  context.update({ "profile.notice": "", "profileEdit.for": String(profile.id), "profileEdit.error": "",
    ...Object.fromEntries(["name", "fullName", "location", "title", "about", "website", "x", "github"].map(key => [`profileEdit.${key}`, profile[key] ?? ""])) });
  context.navigate("profile-edit", { userId: String(profile.id) });
}
