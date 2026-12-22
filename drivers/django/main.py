# Django turns psycopg 3's prepared statements off by default, so plain
# queries are safe. Two things still break behind PgBouncer:
#  - OPTIONS with prepare_threshold and server_side_binding turns prepared
#    statements back on. (With client-side binding, the default, the values are
#    part of the SQL text, so a query rarely repeats often enough to prepare.)
#  - QuerySet.iterator() uses a server-side cursor, which also lives on one
#    server connection. max_prepared_statements does not help with cursors.
#    Fix: DISABLE_SERVER_SIDE_CURSORS = True.
import json, os, threading
from urllib.parse import urlsplit

import django
from django.conf import settings

mode = os.environ.get("MODE", "default")
u = urlsplit(os.environ["DATABASE_URL"])
settings.configure(DATABASES={"default": {
    "ENGINE": "django.db.backends.postgresql",
    "HOST": u.hostname, "PORT": u.port, "USER": u.username, "NAME": u.path[1:],
    "CONN_MAX_AGE": None,
    "OPTIONS": {"prepare_threshold": 5, "server_side_binding": True} if mode == "prepared" else {},
    "DISABLE_SERVER_SIDE_CURSORS": mode == "iterator-fixed",
}})
django.setup()

from django.db import connection, models

class Item(models.Model):
    id = models.IntegerField(primary_key=True)
    name = models.TextField()

    class Meta:
        app_label = "repro"
        db_table = "items"

res = {"ok": 0, "errors": 0, "first_error": ""}
lock = threading.Lock()

def worker(w):
    for i in range(50):
        item_id = (w * 50 + i) % 100 + 1
        try:
            if mode.startswith("iterator"):
                # Small chunks, so one loop needs several FETCHes.
                if len(list(Item.objects.iterator(chunk_size=10))) != 100:
                    raise RuntimeError("iterator returned the wrong number of rows")
            elif Item.objects.get(id=item_id).name != f"item {item_id}":
                raise RuntimeError(f"wrong row for id {item_id}")
            with lock:
                res["ok"] += 1
        except Exception as e:
            with lock:
                res["errors"] += 1
                res["first_error"] = res["first_error"] or str(e).splitlines()[0]
    connection.close()

threads = [threading.Thread(target=worker, args=(w,)) for w in range(8)]
for t in threads: t.start()
for t in threads: t.join()
print(json.dumps({"driver": "django", "mode": mode, **res}))
