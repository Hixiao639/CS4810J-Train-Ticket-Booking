import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const keys = ["nationality", "name", "passport", "expiration", "birth", "gender", "username", "password", "confirm", "email"];
  const body: Record<string, unknown> = Object.fromEntries(keys.map(key => [key, field(context, `reg.${key}`)]));
  body.agree = context.data["reg.agree"] === true;
  const response = await context.api("API-register", { body });
  if (response.status !== 201) { context.update({ "reg.error": errorOf(response.body), flash: "" }); return; }
  context.update({ "reg.error": "", flash: "Registration successful." });
}
