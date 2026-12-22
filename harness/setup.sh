#!/usr/bin/env bash
# Installs dependencies / builds each driver repro.
#   harness/setup.sh            # all
#   harness/setup.sh pgx npgsql # some
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
drivers=("$@")
[ ${#drivers[@]} -eq 0 ] && drivers=($(jq -r "keys[]" "$ROOT/expected.json"))
for d in "${drivers[@]}"; do
  echo "== $d"
  cd "$ROOT/drivers/$d"
  case "$d" in
    node-postgres|postgres-js|drizzle) npm install --no-audit --no-fund --silent ;;
    prisma|prisma-6) npm install --no-audit --no-fund --silent && npx prisma generate --schema schema.prisma >/dev/null ;;
    psycopg|asyncpg|sqlalchemy|django) python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt ;;
    pgx) go mod tidy >/dev/null 2>&1 && go build -o repro . ;;
    pgjdbc) mvn -q dependency:copy-dependencies ;;
    npgsql) dotnet build -c Release -o bin/Release/net9.0 --nologo -v q >/dev/null ;;
    activerecord) bundle config set --local path vendor/bundle && bundle install --quiet ;;
    *) echo "unknown driver $d"; exit 1 ;;
  esac
done
