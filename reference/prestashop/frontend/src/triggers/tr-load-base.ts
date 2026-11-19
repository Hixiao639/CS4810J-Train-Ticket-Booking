import type { UiTriggerContext } from "../ui-runtime";
import { loadCart } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "menu.open": false, "search.open": false, quickView: null, added: null, "signin.prompt": "" });
  const session = await context.api("API-session-current");
  if (session.status === 200) context.update({ user: (session.body as { user: unknown }).user });
  await loadCart(context);
}
