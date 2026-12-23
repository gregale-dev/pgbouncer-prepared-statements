# Prepared statements behind PgBouncer: a tested fix for every driver and ORM

[![matrix](https://github.com/gregale-dev/pgbouncer-prepared-statements/actions/workflows/matrix.yml/badge.svg)](https://github.com/gregale-dev/pgbouncer-prepared-statements/actions/workflows/matrix.yml)

Your app works locally, then behind PgBouncer (or any pooler in **transaction mode**) it starts throwing errors like these:

```
ERROR: prepared statement "S_1" already exists                 -- pgjdbc
ERROR: prepared statement "_pg3_0" already exists              -- psycopg 3
prepared statement "__asyncpg_stmt_2__" does not exist         -- asyncpg
ERROR: prepared statement "stmtcache_aa5a55..." does not exist -- pgx
PG::InvalidSqlStatementName: prepared statement "a1" does not exist  -- Rails
42P05: prepared statement "_auto0" already exists              -- Npgsql
prepared statement "4l6qrbbfoen2" does not exist               -- postgres.js
prepared statement "s2" does not exist                         -- Prisma 6
cursor "_django_curs_6187233280_sync_1" does not exist         -- Django .iterator()
```

This repo reproduces each of those errors with a real driver and checks the fix, all against a real PgBouncer, in CI every week. **The tables below come from tests that pass**: if a driver release changes its behaviour, the build goes red.

## The fix, per driver

| Driver | Breaks by default? | Fix (one line) |
|---|---|---|
| **node-postgres** (`pg`) | No. Only if you pass `name:` | Don't pass `name` in `pool.query({ name, text })` |
| **postgres.js** | Only inside `sql.begin()`; outside a transaction it silently re-prepares and retries | `postgres(url, { prepare: false })` |
| **psycopg 3** | Yes, after 5 runs of the same query | `psycopg.connect(url, prepare_threshold=None)` |
| **asyncpg** | Yes | `asyncpg.create_pool(url, statement_cache_size=0)` |
| **pgx v5** (Go) | Yes | `?default_query_exec_mode=exec` in the connection string |
| **pgjdbc** (Java, Spring, Hibernate) | Yes, after 5 runs | `?prepareThreshold=0` in the JDBC URL |
| **Npgsql** (.NET) | No. Only with `cmd.Prepare()` or `Max Auto Prepare` | Leave `Max Auto Prepare` at 0; add `No Reset On Close=true` |
| **Rails / ActiveRecord** | Yes | `prepared_statements: false` in `database.yml` (or `?prepared_statements=false`) |

## The fix, per ORM

| ORM | Breaks by default? | Fix (one line) |
|---|---|---|
| **Prisma 7** (`@prisma/adapter-pg`) | No. Only if you pass `statementNameGenerator` | Nothing to do |
| **Prisma 6** | Yes | Add `?pgbouncer=true` to `DATABASE_URL` |
| **Drizzle** on node-postgres | No. Only with `.prepare("name")` | Don't call `.prepare("name")` |
| **Drizzle** on postgres.js | No. Only with `.prepare("name")` inside `db.transaction()` | `postgres(url, { prepare: false })` |
| **SQLAlchemy** on asyncpg | Yes | `create_async_engine(url, connect_args={"statement_cache_size": 0})` |
| **SQLAlchemy** on psycopg 3 | Yes, after 5 runs | `create_engine(url, connect_args={"prepare_threshold": None})` |
| **Django** queries | No. Only if `OPTIONS` sets both `prepare_threshold` and `server_side_binding` | Leave them unset |
| **Django** `.iterator()` | Yes, **even with `max_prepared_statements` on** | `"DISABLE_SERVER_SIDE_CURSORS": True` in `DATABASES` |

Three things that surprised us:

- **Django's `.iterator()` is a different problem with the same cause.** It uses a server-side cursor, which also lives on one Postgres connection. PgBouncer tracks prepared statements, not cursors, so its setting doesn't help.
- **SQLAlchemy with asyncpg needs one setting.** You may see advice to also set `prepared_statement_name_func` to a UUID function and turn off SQLAlchemy's own cache. With the versions tested here, `statement_cache_size=0` is enough.
- **SQLAlchemy with psycopg can look fine in testing.** psycopg forgets its prepared statements on `ROLLBACK`, so code that only reads and never commits may not fail until you ship something that does.

## Or fix it in PgBouncer

PgBouncer 1.21+ tracks protocol-level prepared statements itself when `max_prepared_statements` is above 0, and since **1.24 the default is 200**. Every driver and ORM here passes in that configuration, defaults included, except Django's `.iterator()` (see the `on` rows below). If you run an older PgBouncer, or a managed pooler where you can't change the setting, use the driver fix.

**Run PgBouncer 1.26.2 or later, whichever fix you choose.** Before 1.26.2, a client with one valid login could run SQL as another user in transaction mode ([CVE-2026-145683](https://www.pgbouncer.org/changelog.html)), whatever `max_prepared_statements` is. The same release fixes CVE-2026-145681, a double free in prepared statement support. Check yours with `SHOW VERSION;` in the admin console.

The two settings don't conflict: the driver fixes also pass with `max_prepared_statements=200`. They cost an extra round trip or a re-plan per query, so turn them on only where the pooler can't track statements.

## Why it happens

In transaction mode, PgBouncer hands your client a different Postgres connection for each transaction. A prepared statement lives on one Postgres connection. So the driver prepares `S_1` on server connection A, and its next transaction lands on server connection B, where `S_1` does not exist. Or another client then lands on A and tries to prepare its own `S_1`, which already exists. With `max_prepared_statements > 0`, PgBouncer tracks each client's statements and prepares them on whichever server connection the client gets.

For a longer explanation, including what still breaks with the setting on, read [prepared statement already exists: PgBouncer and Prisma fix](https://gregale.dev/articles/prepared-statement-already-exists).

## Results

Latest local run (PgBouncer 1.26.1, Postgres 17, `default_pool_size = 2`, 8 client connections × 50 queries). `off` = `max_prepared_statements = 0`, `on` = `200`:

<details>
<summary>All 68 results</summary>

```
DRIVER         MODE                  PREP  EXPECTED RESULT   DETAIL
activerecord   default               off   fail     fail     71 errors: PG::InvalidSqlStatementName: ERROR:  prepared statement "a1" does not exist
activerecord   default               on    pass     pass     400 queries ok
activerecord   fixed                 off   pass     pass     400 queries ok
activerecord   fixed                 on    pass     pass     400 queries ok
asyncpg        default               off   fail     fail     191 errors: prepared statement "__asyncpg_stmt_1__" does not exist
asyncpg        default               on    pass     pass     400 queries ok
asyncpg        fixed                 off   pass     pass     400 queries ok
asyncpg        fixed                 on    pass     pass     400 queries ok
django         default               off   pass     pass     400 queries ok
django         default               on    pass     pass     400 queries ok
django         iterator              off   fail     fail     398 errors: portal "_django_curs_6218149888_sync_1" does not exist
django         iterator              on    fail     fail     397 errors: cursor "_django_curs_6187233280_sync_1" does not exist
django         iterator-fixed        off   pass     pass     400 queries ok
django         iterator-fixed        on    pass     pass     400 queries ok
django         prepared              off   fail     fail     58 errors: prepared statement "_pg3_0" already exists
django         prepared              on    pass     pass     400 queries ok
drizzle        default               off   pass     pass     400 queries ok
drizzle        default               on    pass     pass     400 queries ok
drizzle        named                 off   fail     fail     181 errors: prepared statement "item_by_id" already exists
drizzle        named                 on    pass     pass     400 queries ok
drizzle        postgres-js           off   pass     pass     400 queries ok
drizzle        postgres-js           on    pass     pass     400 queries ok
drizzle        postgres-js-fixed     off   pass     pass     400 queries ok
drizzle        postgres-js-fixed     on    pass     pass     400 queries ok
drizzle        postgres-js-prepared  off   fail     fail     109 errors: prepared statement "azfpaxziaom2" does not exist
drizzle        postgres-js-prepared  on    pass     pass     400 queries ok
node-postgres  default               off   pass     pass     400 queries ok
node-postgres  default               on    pass     pass     400 queries ok
node-postgres  named                 off   fail     fail     277 errors: prepared statement "item_by_id" already exists
node-postgres  named                 on    pass     pass     400 queries ok
npgsql         auto-prepare          off   fail     fail     137 errors: 42P05: prepared statement "_auto0" already exists
npgsql         auto-prepare          on    pass     pass     400 queries ok
npgsql         default               off   pass     pass     400 queries ok
npgsql         default               on    pass     pass     400 queries ok
pgjdbc         default               off   fail     fail     34 errors: ERROR: prepared statement "S_1" already exists
pgjdbc         default               on    pass     pass     400 queries ok
pgjdbc         fixed                 off   pass     pass     400 queries ok
pgjdbc         fixed                 on    pass     pass     400 queries ok
pgx            default               off   fail     fail     300 errors: ERROR: prepared statement "stmtcache_aa5a550ff142cebfd7d51d967a57adaa15ec448e6
pgx            default               on    pass     pass     400 queries ok
pgx            fixed                 off   pass     pass     400 queries ok
pgx            fixed                 on    pass     pass     400 queries ok
postgres-js    default               off   pass     pass     400 queries ok
postgres-js    default               on    pass     pass     400 queries ok
postgres-js    fixed-transaction     off   pass     pass     400 queries ok
postgres-js    fixed-transaction     on    pass     pass     400 queries ok
postgres-js    transaction           off   fail     fail     92 errors: prepared statement "9ugqwh9d9qj2" does not exist
postgres-js    transaction           on    pass     pass     400 queries ok
prisma         default               off   pass     pass     400 queries ok
prisma         default               on    pass     pass     400 queries ok
prisma         named                 off   fail     fail     210 errors: Database error. Code: `42P05`. Message: `prepared statement "prisma_99123ad057
prisma         named                 on    pass     pass     400 queries ok
prisma-6       default               off   fail     fail     189 errors: prepared statement "s2" does not exist
prisma-6       default               on    pass     pass     400 queries ok
prisma-6       fixed                 off   pass     pass     400 queries ok
prisma-6       fixed                 on    pass     pass     400 queries ok
psycopg        default               off   fail     fail     56 errors: prepared statement "_pg3_0" already exists
psycopg        default               on    pass     pass     400 queries ok
psycopg        fixed                 off   pass     pass     400 queries ok
psycopg        fixed                 on    pass     pass     400 queries ok
sqlalchemy     asyncpg               off   fail     fail     130 errors: (sqlalchemy.dialects.postgresql.asyncpg.ProgrammingError) prepared statement "
sqlalchemy     asyncpg               on    pass     pass     400 queries ok
sqlalchemy     asyncpg-fixed         off   pass     pass     400 queries ok
sqlalchemy     asyncpg-fixed         on    pass     pass     400 queries ok
sqlalchemy     psycopg               off   fail     fail     43 errors: (psycopg.errors.DuplicatePreparedStatement) prepared statement "_pg3_0" already
sqlalchemy     psycopg               on    pass     pass     400 queries ok
sqlalchemy     psycopg-fixed         off   pass     pass     400 queries ok
sqlalchemy     psycopg-fixed         on    pass     pass     400 queries ok
```

</details>

Each driver's code is in [`drivers/`](drivers), with the fix commented at the top of the file. Versions tested: pg 8.23, postgres.js 3.4, psycopg 3.3, asyncpg 0.32, pgx 5.13, pgjdbc 42.7, Npgsql 9.0, ActiveRecord 8.1, Prisma 7.10 and 6.19, Drizzle 0.45, SQLAlchemy 2.1, Django 6.1. CI shows the latest run for each driver.

## Run it yourself

You need `postgres`/`initdb`, `pgbouncer` and `jq`, plus the toolchain of each driver you test.

```sh
harness/setup.sh pgx psycopg     # install deps / build (omit names for all)
harness/run.sh pgx psycopg       # start Postgres + 2 PgBouncers, run, compare
```

`run.sh` starts its own throwaway Postgres and two PgBouncers (`max_prepared_statements` 0 and 200) on private ports, and exits non-zero if any result differs from [`expected.json`](expected.json). Set `PG_BIN` if `initdb` is not on your `PATH`.

## Add a driver

1. Add `drivers/<name>/` with an executable `run` that reads `DATABASE_URL` and `MODE`, runs the workload (8 concurrent connections, 50 × `select name from items where id = $1`), and prints one JSON line: `{"driver":..., "mode":..., "ok":N, "errors":N, "first_error":"..."}`.
2. Add a `case` to `harness/setup.sh` and an entry to `expected.json`.
3. Add it to the matrix in `.github/workflows/matrix.yml`.

Wanted: Ecto, Diesel/sqlx, Hibernate settings, Sequel. PRs welcome.

---

Maintained by [Gregale](https://gregale.dev). Our managed Postgres runs behind a transaction-mode pooler, so we keep this matrix up to date for our own users and everyone else.

License: MIT
