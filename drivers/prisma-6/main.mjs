// Prisma 6 and earlier use a built-in query engine that names its prepared
// statements s0, s1, ... on every connection, so clients collide.
// Fix: add ?pgbouncer=true to DATABASE_URL.
import { PrismaClient } from "@prisma/client";

const mode = process.env.MODE ?? "default";
const url = process.env.DATABASE_URL + "?connection_limit=8" + (mode === "fixed" ? "&pgbouncer=true" : "");
const prisma = new PrismaClient({ datasources: { db: { url } }, log: [] });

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
      firstError ||= e.message.match(/prepared statement [^,]*?(already exists|does not exist)/)?.[0].replaceAll("\\", "") ?? e.message.trim().split("\n").pop();
    }
  }
}
await Promise.all([...Array(8).keys()].map(worker));
await prisma.$disconnect();
console.log(JSON.stringify({ driver: "prisma-6", mode, ok, errors, first_error: firstError }));
