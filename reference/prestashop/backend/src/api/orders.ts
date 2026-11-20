import type Database from "better-sqlite3";
import { randomBytes } from "node:crypto";
import { cart, CART_COOKIE, cartToken, customer, fail, ok, text, type Handler } from "./common.js";

type Address = { firstName: string; lastName: string; address: string; postalCode: string; city: string; country: string; phone: string };
const format = (address: Address) => `${address.firstName} ${address.lastName}\n${address.address}\n${address.postalCode} ${address.city}\n${address.country}\n${address.phone}`;
const addressOf = (connection: Database.Database, id: number, customerId: number) =>
  connection.prepare('SELECT "first_name" AS "firstName", "last_name" AS "lastName", "address", "postal_code" AS "postalCode", "city", "country", "phone" FROM "Address" WHERE "id" = ? AND "customer_id" = ?').get(id, customerId) as Address | undefined;

function detail(connection: Database.Database, reference: string) {
  const order = connection.prepare('SELECT "reference", "placed_at" AS "placedAt", "status", "carrier", "payment", "shipping", "total", "address", "invoice_address" AS "invoiceAddress", "customer_id" AS "customerId" FROM "Orders" WHERE "reference" = ?').get(reference) as Record<string, unknown> | undefined;
  if (!order) return undefined;
  return { ...order as { customerId: number; reference: string }, items: connection.prepare('SELECT "name", "size", "color", "price", "quantity", "combination_id" AS "combinationId" FROM "OrderItem" WHERE "reference" = ? ORDER BY "id"').all(reference) };
}

// Payment step requires accepted terms; the cart is emptied once the order exists.
export const place: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in to complete the order.");
  if (request.body.terms !== true) return fail(422, "Please accept the terms of service.");
  if (text(request.body.payment) !== "Bank wire" && text(request.body.payment) !== "Pay by Check") return fail(422, "Please choose a payment method.");
  const token = cartToken(request), current = cart(connection, token);
  if (!current.items.length) return fail(422, "Your cart is empty.");
  const delivery = addressOf(connection, Number(request.body.addressId), user.id);
  if (!delivery) return fail(422, "Please choose a delivery address.");
  const invoice = request.body.invoiceAddressId ? addressOf(connection, Number(request.body.invoiceAddressId), user.id) ?? delivery : delivery;
  const reference = `PS-${randomBytes(4).toString("hex").toUpperCase()}`;
  connection.transaction(() => {
    connection.prepare('INSERT INTO "Orders" ("reference", "customer_id", "placed_at", "status", "carrier", "payment", "shipping", "total", "address", "invoice_address") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
      .run(reference, user.id, "2026-10-06T12:00:00.000Z", "Awaiting bank wire payment", "Delivery", text(request.body.payment), current.shipping, current.total, format(delivery), format(invoice));
    for (const item of current.items as unknown as { combinationId: number; name: string; size: string; color: string; price: number; quantity: number }[]) {
      connection.prepare('INSERT INTO "OrderItem" ("reference", "combination_id", "name", "size", "color", "price", "quantity") VALUES (?, ?, ?, ?, ?, ?, ?)')
        .run(reference, item.combinationId, item.name, item.size, item.color, item.price, item.quantity);
      connection.prepare('UPDATE "Combination" SET "stock" = MAX(0, "stock" - ?) WHERE "id" = ?').run(item.quantity, item.combinationId);
    }
    connection.prepare('DELETE FROM "CartItem" WHERE "cart" = ?').run(token ?? "");
  })();
  return ok({ order: detail(connection, reference) }, 201);
};

export const list: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  const refs = connection.prepare('SELECT "reference" FROM "Orders" WHERE "customer_id" = ? ORDER BY "placed_at" DESC').all(user.id) as { reference: string }[];
  return ok({ orders: refs.map(row => detail(connection, row.reference)) });
};

export const get: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const order = detail(connection, text(request.params.reference));
  if (!order || !user || order.customerId !== user.id) return fail(404, "Order not found");
  return ok({ order });
};

export const reorder: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const order = detail(connection, text(request.params.reference));
  if (!order || !user || order.customerId !== user.id) return fail(404, "Order not found");
  let token = cartToken(request);
  const headers: Record<string, string> = {};
  if (!token || !connection.prepare('SELECT 1 FROM "Cart" WHERE "token" = ?').get(token)) {
    token = randomBytes(16).toString("hex");
    connection.prepare('INSERT INTO "Cart" ("token") VALUES (?)').run(token);
    headers["Set-Cookie"] = `${CART_COOKIE}=${token}; Path=/; SameSite=Lax`;
  }
  for (const item of order.items as { combinationId: number; quantity: number }[]) {
    const existing = connection.prepare('SELECT "id" FROM "CartItem" WHERE "cart" = ? AND "combination_id" = ?').get(token, item.combinationId) as { id: number } | undefined;
    if (existing) connection.prepare('UPDATE "CartItem" SET "quantity" = "quantity" + ? WHERE "id" = ?').run(item.quantity, existing.id);
    else connection.prepare('INSERT INTO "CartItem" ("cart", "combination_id", "quantity") VALUES (?, ?, ?)').run(token, item.combinationId, item.quantity);
  }
  return { status: 200, body: { cart: cart(connection, token) }, headers };
};

// A one-page PDF invoice built by hand; the reference names the download.
export const invoice: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const order = detail(connection, text(request.params.reference)) as ({ reference: string; total: number; items: { name: string; quantity: number; price: number }[]; customerId: number } | undefined);
  if (!order || !user || order.customerId !== user.id) return fail(404, "Order not found");
  const lines = [`Invoice ${order.reference}`, ...order.items.map(item => `${item.quantity} x ${item.name} - USD ${item.price.toFixed(2)}`), `Total USD ${order.total.toFixed(2)}`];
  const stream = `BT /F1 14 Tf 50 780 Td ${lines.map((line, index) => `${index ? "0 -22 Td " : ""}(${line.replace(/[()\\]/g, "")}) Tj`).join(" ")} ET`;
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((object, index) => { offsets.push(pdf.length); pdf += `${index + 1} 0 obj\n${object}\nendobj\n`; });
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map(offset => `${String(offset).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return { status: 200, body: pdf, headers: { "Content-Type": "application/pdf", "Content-Disposition": `attachment; filename="invoice-${order.reference}.pdf"` } };
};
