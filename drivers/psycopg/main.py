# psycopg 3 prepares a query on the server after it has run 5 times on a
# connection (prepare_threshold=5). Fix: prepare_threshold=None.
import json, os, threading
import psycopg

mode = os.environ.get("MODE", "default")
kwargs = {"prepare_threshold": None} if mode == "fixed" else {}
ok = errors = 0
first_error = ""
lock = threading.Lock()

def worker(w):
    global ok, errors, first_error
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, **kwargs) as conn:
        for i in range(50):
            try:
                conn.execute("select name from items where id = %s", ((w * 50 + i) % 100 + 1,)).fetchone()
                with lock:
                    ok += 1
            except psycopg.Error as e:
                with lock:
                    errors += 1
                    first_error = first_error or str(e).splitlines()[0]

threads = [threading.Thread(target=worker, args=(w,)) for w in range(8)]
for t in threads: t.start()
for t in threads: t.join()
print(json.dumps({"driver": "psycopg", "mode": mode, "ok": ok, "errors": errors, "first_error": first_error}))
