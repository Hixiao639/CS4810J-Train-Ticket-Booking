import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "filter.inStock": false, "filter.onSale": false, "filter.size": [], "filter.color": [], "filter.composition": [], "filter.brand": [], "filter.min": "",
    "listing.page": 1, "filter.session": Number(context.data["filter.session"] ?? 0) + 1 });
}
