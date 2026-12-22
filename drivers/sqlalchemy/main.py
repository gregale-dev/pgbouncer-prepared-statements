# SQLAlchemy inherits the behaviour of the driver under it.
#  - postgresql+psycopg: breaks after 5 runs. Fix: prepare_threshold=None.
#    (psycopg forgets its statements on ROLLBACK, so code that never commits
#    can look fine. This test commits.)
#  - postgresql+asyncpg: breaks right away. Fix: statement_cache_size=0.
#    asyncpg then uses unnamed statements and sends them again on every run, so
#    SQLAlchemy's own cache (prepared_statement_cache_size) and
#    prepared_statement_name_func can stay at their defaults.
import asyncio, json, os, subprocess, sys, threading

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine

mode = os.environ.get("MODE", "default")
rest = os.environ["DATABASE_URL"].split("://", 1)[1]
query = text("select name from items where id = :id")
other_query = text("select 'other ' || name from items where id = :id")
res = {"ok": 0, "errors": 0, "first_error": ""}
lock = threading.Lock()

def record(err=None):
    with lock:
        if err is None:
            res["ok"] += 1
        else:
            res["errors"] += 1
            res["first_error"] = res["first_error"] or str(err).splitlines()[0]

def check(name, item_id, prefix=""):
    want = f"{prefix}item {item_id}"
    if name != want:
        raise RuntimeError(f"WRONG RESULT, no error from Postgres: wanted {want!r}, got {name!r}")

def run_psycopg():
    args = {"prepare_threshold": None} if mode == "psycopg-fixed" else {}
    engine = create_engine(f"postgresql+psycopg://{rest}", pool_size=8, connect_args=args)

    def worker(w):
        for i in range(50):
            item_id = (w * 50 + i) % 100 + 1
            try:
                with engine.begin() as conn:
                    check(conn.scalar(query, {"id": item_id}), item_id)
                record()
            except Exception as e:
                record(e)

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(8)]
    for t in threads: t.start()
    for t in threads: t.join()
    engine.dispose()

async def run_asyncpg(first_worker):
    args = {"statement_cache_size": 0} if mode == "asyncpg-fixed" else {}
    engine = create_async_engine(f"postgresql+asyncpg://{rest}", pool_size=4, connect_args=args)

    async def worker(w):
        for i in range(50):
            item_id = (w * 50 + i) % 100 + 1
            # Alternate two queries: with one query, a stale unnamed statement
            # would be the right one by luck.
            q, prefix = (query, "") if i % 2 else (other_query, "other ")
            try:
                async with engine.begin() as conn:
                    name = await conn.scalar(q, {"id": item_id})
                check(name, item_id, prefix)
                record()
            except Exception as e:
                record(e)

    await asyncio.gather(*(worker(first_worker + w) for w in range(4)))
    await engine.dispose()

if len(sys.argv) > 1:
    asyncio.run(run_asyncpg(int(sys.argv[1])))
elif mode.startswith("asyncpg"):
    # asyncpg numbers its statements per process, so one process never collides
    # with itself. Use two, like a real multi-worker deployment.
    procs = [subprocess.Popen([sys.executable, __file__, w], stdout=subprocess.PIPE, text=True) for w in ("0", "4")]
    for p in procs:
        part = json.loads(p.communicate()[0].splitlines()[-1])
        res["ok"] += part["ok"]
        res["errors"] += part["errors"]
        res["first_error"] = res["first_error"] or part["first_error"]
else:
    run_psycopg()
print(json.dumps({"driver": "sqlalchemy", "mode": mode, **res}))
