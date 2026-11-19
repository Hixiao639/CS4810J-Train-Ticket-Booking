import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "pax.dialog": "add", "pax.error": "", ...Object.fromEntries(["nationality", "name", "passport", "expiration", "birth", "gender", "email", "mobile"].map(key => [`paxf.${key}`, ""])), "paxf.type": "Adult" });
}
