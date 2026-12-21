# asyncpg caches a named prepared statement for every query
# (statement_cache_size=100). Fix: statement_cache_size=0.
import asyncio, json, os
import asyncpg

mode = os.environ.get("MODE", "default")

async def main():
    kwargs = {"statement_cache_size": 0} if mode == "fixed" else {}
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], min_size=8, max_size=8, **kwargs)
    res = {"ok": 0, "errors": 0, "first_error": ""}

    async def worker(w):
        for i in range(50):
            try:
                await pool.fetchval("select name from items where id = $1", (w * 50 + i) % 100 + 1)
                res["ok"] += 1
            except Exception as e:
                res["errors"] += 1
                res["first_error"] = res["first_error"] or str(e).splitlines()[0]

    await asyncio.gather(*(worker(w) for w in range(8)))
    await pool.close()
    print(json.dumps({"driver": "asyncpg", "mode": mode, **res}))

asyncio.run(main())
