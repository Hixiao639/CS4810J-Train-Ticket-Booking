import type { UiTriggerContext } from "../ui-runtime";
import { flash } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await context.api("API-session-logout");
  context.update({ user: null, ...flash("Logout successful.") });
  context.navigate("home");
}
