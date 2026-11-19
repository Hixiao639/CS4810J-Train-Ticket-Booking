import type { UiTriggerContext } from "../ui-runtime";
import { closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ ...closePopovers, "editor.open": true, "editor.id": "", "editor.title": "", "editor.content": "",
    "editor.pinned": false, "editor.color": "Default", "editor.labels": [], "editor.palette": false });
}
