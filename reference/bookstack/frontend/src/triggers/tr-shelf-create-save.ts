import type { UiTriggerContext } from "../ui-runtime";
import { metadata, emptyForm, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-shelf-create", { body: metadata(context) });
  if (response.status !== 201) { context.update({ "form.error": errorOf(response.body) }); return; }
  context.update(emptyForm);
  context.navigate("shelves");
}
