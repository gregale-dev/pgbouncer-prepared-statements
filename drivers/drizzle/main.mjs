// Drizzle inherits the behaviour of the driver under it.
//  - drizzle-orm/node-postgres: safe, unless you call .prepare("name").
//  - drizzle-orm/postgres-js: also safe, because Drizzle passes prepare: false
//    for you. Calling .prepare("name") turns it on, and that breaks inside
//    db.transaction(). Fix: postgres(url, { prepare: false }).
import { eq, sql } from "drizzle-orm";
import { drizzle as drizzlePg } from "drizzle-orm/node-postgres";
import { drizzle as drizzlePostgresJs } from "drizzle-orm/postgres-js";
import { integer, pgTable, text } from "drizzle-orm/pg-core";
import pg from "pg";
import postgres from "postgres";

const mode = process.env.MODE ?? "default";
const url = process.env.DATABASE_URL;
const items = pgTable("items", { id: integer().primaryKey(), name: text().notNull() });

let run, close;
if (mode.startsWith("postgres-js")) {
  const client = postgres(url, { max: 8, ...(mode.endsWith("fixed") ? { prepare: false } : {}) });
  const db = drizzlePostgresJs(client);
  run = mode === "postgres-js"
    ? (id) => db.transaction((tx) => tx.select().from(items).where(eq(items.id, id)))
    : (id) => db.transaction((tx) =>
        tx.select().from(items).where(eq(items.id, sql.placeholder("id"))).prepare("item_by_id").execute({ id }));
  close = () => client.end();
} else {
  const pool = new pg.Pool({ connectionString: url, max: 8 });
  const db = drizzlePg(pool);
  const named = db.select().from(items).where(eq(items.id, sql.placeholder("id"))).prepare("item_by_id");
  run = mode === "named"
    ? (id) => named.execute({ id })
    : (id) => db.select().from(items).where(eq(items.id, id));
  close = () => pool.end();
}

let ok = 0, errors = 0, firstError = "";
async function worker(w) {
  for (let i = 0; i < 50; i++) {
    const id = ((w * 50 + i) % 100) + 1;
    try {
      const [item] = await run(id);
      if (item?.name !== `item ${id}`) throw new Error(`wrong row for id ${id}`);
      ok++;
    } catch (e) {
      errors++; firstError ||= (e.cause ?? e).message; // Drizzle wraps the driver error
    }
  }
}
await Promise.all([...Array(8).keys()].map(worker));
await close();
console.log(JSON.stringify({ driver: "drizzle", mode, ok, errors, first_error: firstError }));
