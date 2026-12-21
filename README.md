# Prepared statements behind PgBouncer: a tested fix for every driver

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
```

This repo reproduces each of those errors with a real driver and checks the fix, all against a real PgBouncer, in CI every week. **Every row in the table below is a test that passes**: if a driver release changes its behaviour, the build goes red.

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

**Or fix it in PgBouncer instead**: PgBouncer 1.21+ tracks protocol-level prepared statements itself when `max_prepared_statements` is above 0, and since **1.24 the default is 200**. Every driver passes in that configuration, defaults included (see the `on` column below). If you run an older PgBouncer, or a managed pooler where you can't change the setting, use the driver fix.

The two settings don't conflict: the driver fixes also pass with `max_prepared_statements=200`. They cost an extra round trip or a re-plan per query, so turn them on only where the pooler can't track statements.

## Why it happens

In transaction mode, PgBouncer hands your client a different Postgres connection for each transaction. A prepared statement lives on one Postgres connection. So the driver prepares `S_1` on server connection A, and its next transaction lands on server connection B, where `S_1` does not exist. Or another client then lands on A and tries to prepare its own `S_1`, which already exists. With `max_prepared_statements > 0`, PgBouncer tracks each client's statements and prepares them on whichever server connection the client gets.

## Results

Latest local run (PgBouncer 1.26.1, Postgres 17, `default_pool_size = 2`, 8 client connections × 50 queries). `off` = `max_prepared_statements = 0`, `on` = `200`:

```
DRIVER         MODE               PREP  EXPECTED RESULT   DETAIL
activerecord   default            off   fail     fail     18 errors: PG::InvalidSqlStatementName: ERROR:  prepared statement "a1" does not exist
activerecord   default            on    pass     pass     400 queries ok
activerecord   fixed              off   pass     pass     400 queries ok
activerecord   fixed              on    pass     pass     400 queries ok
asyncpg        default            off   fail     fail     192 errors: prepared statement "__asyncpg_stmt_2__" does not exist
asyncpg        default            on    pass     pass     400 queries ok
asyncpg        fixed              off   pass     pass     400 queries ok
asyncpg        fixed              on    pass     pass     400 queries ok
node-postgres  default            off   pass     pass     400 queries ok
node-postgres  default            on    pass     pass     400 queries ok
node-postgres  named              off   fail     fail     175 errors: prepared statement "item_by_id" already exists
node-postgres  named              on    pass     pass     400 queries ok
npgsql         auto-prepare       off   fail     fail     134 errors: 42P05: prepared statement "_auto0" already exists
npgsql         auto-prepare       on    pass     pass     400 queries ok
npgsql         default            off   pass     pass     400 queries ok
npgsql         default            on    pass     pass     400 queries ok
pgjdbc         default            off   fail     fail     17 errors: ERROR: prepared statement "S_1" already exists
pgjdbc         default            on    pass     pass     400 queries ok
pgjdbc         fixed              off   pass     pass     400 queries ok
pgjdbc         fixed              on    pass     pass     400 queries ok
pgx            default            off   fail     fail     300 errors: ERROR: prepared statement "stmtcache_aa5a550ff142cebfd7d51d967a57adaa15ec448e6
pgx            default            on    pass     pass     400 queries ok
pgx            fixed              off   pass     pass     400 queries ok
pgx            fixed              on    pass     pass     400 queries ok
postgres-js    default            off   pass     pass     400 queries ok
postgres-js    default            on    pass     pass     400 queries ok
postgres-js    fixed-transaction  off   pass     pass     400 queries ok
postgres-js    fixed-transaction  on    pass     pass     400 queries ok
postgres-js    transaction        off   fail     fail     86 errors: prepared statement "4l6qrbbfoen2" does not exist
postgres-js    transaction        on    pass     pass     400 queries ok
psycopg        default            off   fail     fail     16 errors: prepared statement "_pg3_0" already exists
psycopg        default            on    pass     pass     400 queries ok
psycopg        fixed              off   pass     pass     400 queries ok
psycopg        fixed              on    pass     pass     400 queries ok
```

Each driver's code is in [`drivers/`](drivers), with the fix commented at the top of the file. Versions tested: pg 8.23, postgres.js 3.4, psycopg 3.3, asyncpg 0.32, pgx 5.13, pgjdbc 42.7, Npgsql 9.0, ActiveRecord 8.1. CI shows the latest run for each driver.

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

Wanted: Prisma, Drizzle, SQLAlchemy, Django, Ecto, Diesel/sqlx, Hibernate settings, Sequel. PRs welcome.

---

Maintained by [Gregale](https://gregale.dev). Our managed Postgres runs behind a transaction-mode pooler, so we keep this matrix up to date for our own users and everyone else.

License: MIT
