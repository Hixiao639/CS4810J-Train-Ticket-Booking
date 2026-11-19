import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const value = String(context.input.value ?? "Profile");
  context.update({ "profile.tab": value === "Reputation" ? "Reputation" : "Summary" });
}
