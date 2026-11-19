import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-register", { body: { title: field(context, "reg.title"), firstName: field(context, "reg.first"), lastName: field(context, "reg.last"),
    email: field(context, "reg.email"), password: field(context, "reg.password"), birthdate: field(context, "reg.birthdate"),
    offers: context.data["reg.offers"] === true, newsletter: context.data["reg.newsletter"] === true, terms: context.data["reg.terms"] === true } });
  if (response.status !== 201) { context.update({ "reg.error": errorOf(response.body) }); return; }
  context.update({ user: (response.body as { user: unknown }).user, "reg.error": "" });
  context.navigate("home");
}
