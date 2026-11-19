import type Database from "better-sqlite3";
import { hashPassword } from "../api/auth.js";

const ACCOUNTS = ["user", "checkout_user", "checkout_address_user", "checkout_new_address_user", "checkout_invoice_user", "checkout_6_6_user", "checkout_6_7_user",
  "profile_user", "address_view_user", "address_create_user", "address_edit_user", "address_delete_user", "order_history_user", "wishlist_view_user",
  "wishlist_create_user", "wishlist_rename_user", "wishlist_delete_user", "wishlist_remove_user", "wishlist_cart_user"];
const SIZES = ["S", "M", "L", "XL"];
const REGULAR_FIT = "Regular fit, round neckline, short sleeves. Made of extra long staple pima cotton.";
// [name, price, regular, stock, brand, composition, colors, sizes, popular]
const PRODUCTS: [string, number, number, number, string, string, string[], string[], boolean][] = [
  ["Hummingbird detail t-shirt", 24, 30, 50, "Hummingbird", "Cotton", ["White", "Black"], ["M", "L"], true],
  ["Hummingbird cart t-shirt", 25, 25, 40, "Hummingbird", "Cotton", ["White", "Black"], SIZES, true],
  ["Hummingbird checkout-step t-shirt", 26, 26, 40, "Hummingbird", "Cotton", ["White", "Black"], SIZES, true],
  ["Hummingbird order-confirmation t-shirt", 27, 27, 40, "Hummingbird", "Cotton", ["White", "Black"], SIZES, true],
  ["Hummingbird order-complete t-shirt", 28, 28, 40, "Hummingbird", "Cotton", ["White", "Black"], SIZES, false],
  ["Hummingbird order-history t-shirt", 29, 29, 40, "Hummingbird", "Cotton", ["White", "Black"], SIZES, false],
  ["Hummingbird wishlist t-shirt", 30, 30, 40, "Hummingbird", "Cotton", ["White", "Black"], SIZES, false],
  ["White t-shirt", 22, 22, 30, "Studio Basics", "Cotton", ["White"], ["S", "M", "L"], true],
  ["Black mug", 12, 12, 0, "Studio Basics", "Ceramic", ["Black"], ["One size"], false],
  ["Catalog item 1", 15, 15, 20, "Studio Basics", "Polyester", ["Black"], ["S", "L"], false],
  ["Catalog item 2", 16, 16, 20, "Studio Basics", "Polyester", ["Black"], ["S", "L"], false],
  ["Catalog item 3", 17, 17, 20, "Studio Basics", "Polyester", ["Black"], ["S", "L"], false],
  ["Catalog item 4", 18, 18, 20, "Studio Basics", "Polyester", ["Black"], ["S", "L"], false],
];

export function seedDatabase(connection: Database.Database): void {
  if (connection.prepare('SELECT 1 FROM "Customer" LIMIT 1').get()) return;
  connection.transaction(() => {
    const password = hashPassword("ShopPass123!");
    const customers: Record<string, number> = {};
    for (const account of ACCOUNTS) customers[account] = Number(connection.prepare('INSERT INTO "Customer" ("email", "password_hash", "first_name", "last_name", "title") VALUES (?, ?, ?, ?, ?)')
      .run(`prestashop_${account}@example.com`, password, "Store", "User", "Mr.").lastInsertRowid);
    const products: Record<string, number> = {};
    PRODUCTS.forEach(([name, price, regular, stock, brand, composition, colors, sizes, popular], index) => {
      const id = index + 1;
      products[name] = id;
      const reference = name === "Hummingbird detail t-shirt" ? "HB-DETAIL" : `PS-${String(id).padStart(3, "0")}`;
      const description = name.includes("mug") ? "A sturdy ceramic mug for morning coffee." : REGULAR_FIT;
      connection.prepare('INSERT INTO "Product" ("id", "name", "category", "brand", "composition", "reference", "description", "features", "position", "popular") VALUES (?, ?, \'men\', ?, ?, ?, ?, ?, ?, ?)')
        .run(id, name, brand, composition, reference, description, name.includes("mug") ? "Dishwasher safe" : "Regular fit", index, popular ? 1 : 0);
      const combination = connection.prepare('INSERT INTO "Combination" ("product_id", "size", "color", "price", "regular_price", "stock") VALUES (?, ?, ?, ?, ?, ?)');
      if (name === "Hummingbird detail t-shirt") {
        combination.run(id, "M", "White", 24, 30, 50);
        combination.run(id, "L", "Black", 36, 45, 2);
      } else {
        const ordered = [...sizes].sort((a, b) => Number(b === "M") - Number(a === "M"));
        for (const color of colors) for (const size of ordered) combination.run(id, size, color, price, regular, stock);
      }
    });
    for (const [name, price] of [["Floral summer blouse", 32], ["Linen wrap skirt", 38]] as const) {
      const id = PRODUCTS.length + 1 + (name === "Linen wrap skirt" ? 1 : 0);
      connection.prepare('INSERT INTO "Product" ("id", "name", "category", "brand", "composition", "reference", "description", "features", "position") VALUES (?, ?, \'women\', \'Studio Basics\', \'Linen\', ?, ?, \'Relaxed fit\', ?)')
        .run(id, name, `PS-W${id}`, "Light, breathable everyday wear.", id);
      connection.prepare('INSERT INTO "Combination" ("product_id", "size", "color", "price", "regular_price", "stock") VALUES (?, \'M\', \'White\', ?, ?, 10)').run(id, price, price);
    }
    connection.prepare('INSERT INTO "Review" ("product_id", "author", "title", "body", "rating") VALUES (?, ?, ?, ?, ?)')
      .run(products["Hummingbird detail t-shirt"], "Alex", "Good fit", "Good fit and soft fabric; true to size.", 4);

    const address = "Store User\n1 Commerce Road\n200000 Shanghai\nChina\n13800000020";
    connection.prepare('INSERT INTO "Orders" ("reference", "customer_id", "placed_at", "status", "carrier", "payment", "shipping", "total", "address", "invoice_address") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
      .run("PS-HISTORY-001", customers.order_history_user, "2026-07-18T10:00:00.000Z", "Delivered", "Delivery", "Bank wire", 5, 34, address, address);
    const history = connection.prepare('SELECT "id", "size", "color", "price" FROM "Combination" WHERE "product_id" = ? ORDER BY "id" LIMIT 1').get(products["Hummingbird order-history t-shirt"]) as { id: number; size: string; color: string; price: number };
    connection.prepare('INSERT INTO "OrderItem" ("reference", "combination_id", "name", "size", "color", "price", "quantity") VALUES (?, ?, ?, ?, ?, ?, 1)')
      .run("PS-HISTORY-001", history.id, "Hummingbird order-history t-shirt", history.size, history.color, history.price);
    for (const account of ["wishlist_view_user", "wishlist_remove_user", "wishlist_cart_user"]) {
      const wishlist = Number(connection.prepare('INSERT INTO "Wishlist" ("customer_id", "name") VALUES (?, \'Favorites\')').run(customers[account]).lastInsertRowid);
      connection.prepare('INSERT INTO "WishlistItem" ("wishlist_id", "product_id") VALUES (?, ?)').run(wishlist, products["Hummingbird wishlist t-shirt"]);
    }
  })();
}
