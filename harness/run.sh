#!/usr/bin/env bash
# Starts a throwaway Postgres and two PgBouncers in transaction mode
# (max_prepared_statements=0 and =200), runs every driver in every mode
# against both, and checks each result against expected.json.
#
#   harness/run.sh                 # all drivers
#   harness/run.sh pgx psycopg     # some drivers
#
# Needs: postgres + initdb (PG_BIN or on PATH), pgbouncer, jq, and the
# toolchains for the drivers you run (see harness/setup.sh).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PG_BIN="${PG_BIN:-$(dirname "$(command -v initdb)")}"
PGBOUNCER="${PGBOUNCER:-pgbouncer}"
PG_PORT="${PG_PORT:-55432}"
PORT_OFF="${PORT_OFF:-56432}"
PORT_ON="${PORT_ON:-56433}"
WORK="$(mktemp -d)"
cleanup() {
  for f in "$WORK"/pgb-*.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null || true; done
  "$PG_BIN/pg_ctl" -D "$WORK/pg" -m immediate stop >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

"$PG_BIN/initdb" -D "$WORK/pg" -U app --auth=trust >/dev/null
"$PG_BIN/pg_ctl" -D "$WORK/pg" -l "$WORK/pg.log" \
  -o "-p $PG_PORT -k $WORK -c listen_addresses=127.0.0.1 -c max_connections=100" -w start >/dev/null
"$PG_BIN/createdb" -h 127.0.0.1 -p "$PG_PORT" -U app app
"$PG_BIN/psql" -q -h 127.0.0.1 -p "$PG_PORT" -U app app \
  -c "create table items (id int primary key, name text not null)" \
  -c "insert into items select g, 'item ' || g from generate_series(1, 100) g"

echo '"app" ""' > "$WORK/userlist.txt"
start_pgbouncer() { # name port max_prepared_statements
  cat > "$WORK/pgb-$1.ini" <<INI
[databases]
app = host=127.0.0.1 port=$PG_PORT dbname=app user=app
[pgbouncer]
listen_addr = 127.0.0.1
listen_port = $2
unix_socket_dir =
auth_type = trust
auth_file = $WORK/userlist.txt
pool_mode = transaction
default_pool_size = 2
max_client_conn = 200
max_prepared_statements = $3
ignore_startup_parameters = extra_float_digits,options
logfile = $WORK/pgb-$1.log
pidfile = $WORK/pgb-$1.pid
INI
  "$PGBOUNCER" -d "$WORK/pgb-$1.ini"
  for _ in $(seq 50); do
    "$PG_BIN/pg_isready" -q -h 127.0.0.1 -p "$2" && return 0
    sleep 0.1
  done
  echo "pgbouncer $1 did not start"; cat "$WORK/pgb-$1.log"; exit 1
}
start_pgbouncer off "$PORT_OFF" 0
start_pgbouncer on "$PORT_ON" 200

drivers=("$@")
[ ${#drivers[@]} -eq 0 ] && drivers=($(jq -r "keys[]" "$ROOT/expected.json"))

fail=0
printf '%-14s %-21s %-5s %-8s %-8s %s\n' DRIVER MODE PREP EXPECTED RESULT DETAIL
for d in "${drivers[@]}"; do
  for mode in $(jq -r --arg d "$d" '.[$d] | keys[]' "$ROOT/expected.json"); do
    for prep in off on; do
      port=$PORT_OFF; [ "$prep" = on ] && port=$PORT_ON
      want=$(jq -r --arg d "$d" --arg m "$mode" --arg p "$prep" '.[$d][$m][$p]' "$ROOT/expected.json")
      out=$(cd "$ROOT/drivers/$d" && DATABASE_URL="postgres://app@127.0.0.1:$port/app" MODE="$mode" \
            timeout 120 ./run 2>&1 | tail -n 1) || true
      errors=$(jq -r '.errors // empty' <<<"$out" 2>/dev/null || true)
      if [ -z "$errors" ]; then got=crash; detail="$out"
      elif [ "$errors" = 0 ]; then got=pass; detail="$(jq -r '"\(.ok) queries ok"' <<<"$out")"
      else got=fail; detail="$(jq -r '"\(.errors) errors: \(.first_error)"' <<<"$out")"; fi
      mark=""; [ "$got" != "$want" ] && { mark="  <-- MISMATCH"; fail=1; }
      printf '%-14s %-21s %-5s %-8s %-8s %s%s\n' "$d" "$mode" "$prep" "$want" "$got" "${detail:0:90}" "$mark"
    done
  done
done
exit $fail
