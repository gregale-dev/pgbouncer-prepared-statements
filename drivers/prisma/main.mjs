// Prisma 7 talks to Postgres through node-postgres (@prisma/adapter-pg) and
// sends unnamed statements, so it is safe behind PgBouncer by default.
// It only breaks if you opt in to named statements with
// `statementNameGenerator`. The old `?pgbouncer=true` flag is for Prisma 6
// and earlier: see ../prisma-6.
import { createHash } from "node:crypto";
import { PrismaPg } from "@prisma/adapter-pg";
import { PrismaClient } from "@prisma/client";

const mode = process.env.MODE ?? "default";
const adapter = new PrismaPg(
  { connectionString: process.env.DATABASE_URL, max: 8 },
  mode === "named"
    ? { statementNameGenerator: (q) => "prisma_" + createHash("sha1").update(q.sql).digest("hex").slice(0, 12) }
    : {},
);
const prisma = new PrismaClient({ adapter });

let ok = 0, errors = 0, firstError = "";
async function worker(w) {
  for (let i = 0; i < 50; i++) {
    const id = ((w * 50 + i) % 100) + 1;
    try {
      // findFirst, not findUnique: Prisma batches concurrent findUnique calls.
      const item = await prisma.item.findFirst({ where: { id } });
      if (item?.name !== `item ${id}`) throw new Error(`wrong row for id ${id}`);
      ok++;
    } catch (e) {
      errors++;
      firstError ||= e.message.match(/.*prepared statement.*/)?.[0].trim() ?? e.message.trim().split("\n").pop();
    }
  }
}
await Promise.all([...Array(8).keys()].map(worker));
await prisma.$disconnect();
console.log(JSON.stringify({ driver: "prisma", mode, ok, errors, first_error: firstError }));
