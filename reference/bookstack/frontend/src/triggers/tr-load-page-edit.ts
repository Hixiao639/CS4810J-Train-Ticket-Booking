import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const id = context.params.pageId;
  await loadForm(context, `page:${id}`, async () => {
    const response = await context.api("API-page-get", { params: { id } });
    if (response.status !== 200) return undefined;
    const page = (response.body as { page: { title: string; body: string; draft: boolean; bookId: number } }).page;
    return { "form.title": page.title, "form.body": page.body, "form.draft": page.draft, "form.bookId": String(page.bookId) };
  });
}
