import type { UiTriggerContext } from "../ui-runtime";

export const field = (context: UiTriggerContext, name: string) => String(context.data[name] ?? "");
export const errorsOf = (body: unknown) => {
  const value = body as { errors?: Record<string, string>; error?: string } | null;
  return value?.errors ?? { form: value?.error ?? "The request could not be completed." };
};

export async function loadSession(context: UiTriggerContext) {
  const response = await context.api("API-session-current");
  if (response.status === 200) context.update({ user: (response.body as { user: unknown }).user });
}

export async function loadSidebar(context: UiTriggerContext) {
  const response = await context.api("API-sidebar");
  if (response.status === 200) context.update({ sidebar: response.body });
}

// Feed criteria: the order buttons, an applied custom filter, and the tag page's tag.
export async function loadFeed(context: UiTriggerContext) {
  const filter = (context.data["feed.filter"] ?? null) as { unanswered: boolean; tags: string } | null;
  const query: Record<string, string> = { order: field(context, "feed.order") || "newest" };
  if (context.params.tagName) query.tags = context.params.tagName;
  else if (filter && context.trigger.source !== "UI-home-page" && !String(context.trigger.id).includes("home")) {
    if (filter.unanswered) query.unanswered = "1";
    if (filter.tags) query.tags = filter.tags;
  }
  const response = await context.api("API-question-list", { query });
  if (response.status === 200) context.update({ feed: response.body });
}

export async function loadQuestion(context: UiTriggerContext, record = false) {
  const response = await context.api("API-question-get", { params: { id: context.params.questionId }, query: record ? { record: "1" } : {} });
  if (response.status === 200) context.update({ question: (response.body as { question: unknown }).question });
}

export const postRef = (key: string) => {
  const [type, id] = key.split(":");
  return { postType: type, postId: Number(id) };
};
