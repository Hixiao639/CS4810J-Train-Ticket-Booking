import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const shelf = context.data.shelf as { id: number } | null;
  if (!shelf) return;
  const response = await context.api("API-shelf-delete", { params: { id: String(shelf.id) } });
  if (response.status === 200) { context.update({ "confirm.open": false }); context.navigate("shelves"); }
}
