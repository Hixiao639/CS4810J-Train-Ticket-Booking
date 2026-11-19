import type { UiTriggerContext } from "../ui-runtime";
import { loadProducts } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "filter.inStock": false, "filter.onSale": false, "filter.size": [], "filter.color": [], "filter.composition": [], "filter.brand": [], "filter.min": "",
    sort: "relevance", "listing.page": 1, "filter.session": Number(context.data["filter.session"] ?? 0) + 1, slug: context.params.slug });
  await loadProducts(context);
}
