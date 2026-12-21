// node-postgres (pg). Plain pool.query() sends an unnamed statement every
// time, so it is safe behind PgBouncer in transaction mode. Passing `name`
// creates a named prepared statement on whichever server connection ran it.
import pg from "pg";

const mode = process.env.MODE ?? "default";
const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL, max: 8 });
const sql = "select name from items where id = $1";

let ok = 0, errors = 0, firstError = "";
async function worker(w) {
  for (let i = 0; i < 50; i++) {
    const id = ((w * 50 + i) % 100) + 1;
    try {
      if (mode === "named") {
        // Named prepared statement: breaks without max_prepared_statements.
        await pool.query({ name: "item_by_id", text: sql, values: [id] });
      } else {
        await pool.query(sql, [id]);
      }
      ok++;
    } catch (e) {
      errors++; firstError ||= e.message;
    }
  }
}
await Promise.all([...Array(8).keys()].map(worker));
await pool.end();
console.log(JSON.stringify({ driver: "node-postgres", mode, ok, errors, first_error: firstError }));
