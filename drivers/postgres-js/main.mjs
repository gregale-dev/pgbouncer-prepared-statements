// postgres.js prepares every query by default (prepare: true). When a server
// connection does not have the statement it re-prepares and retries, so plain
// queries survive PgBouncer in transaction mode. Inside sql.begin() the first
// error aborts the transaction, so the retry cannot help.
// Fix: prepare: false.
import postgres from "postgres";

const mode = process.env.MODE ?? "default";
const sql = postgres(process.env.DATABASE_URL, {
  max: 8,
  ...(mode.startsWith("fixed") ? { prepare: false } : {}),
});

let ok = 0, errors = 0, firstError = "";
async function worker(w) {
  for (let i = 0; i < 50; i++) {
    const id = ((w * 50 + i) % 100) + 1;
    try {
      if (mode.endsWith("transaction")) {
        await sql.begin((tx) => tx`select name from items where id = ${id}`);
      } else {
        await sql`select name from items where id = ${id}`;
      }
      ok++;
    } catch (e) {
      errors++; firstError ||= e.message;
    }
  }
}
await Promise.all([...Array(8).keys()].map(worker));
await sql.end();
console.log(JSON.stringify({ driver: "postgres-js", mode, ok, errors, first_error: firstError }));
