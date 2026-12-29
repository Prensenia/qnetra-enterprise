#!/usr/bin/env bash
# Restore a dump (and, if present, the evidence archive) from a backup folder.
#
# This overwrites live tables, so it refuses to run without --yes. The evidence
# volume is only replaced when the archives are named in the command; a missing
# archive restores the database alone and says so.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB_NAME="${POSTGRES_DB:-qnetra_enterprise}"
DB_USER="${POSTGRES_USER:-qnetra_admin}"
COMPOSE_FILE="${COMPOSE_FILE:-$REPO_ROOT/docker-compose.yml}"
CONTAINER="${POSTGRES_CONTAINER:-q-netra-postgres-1}"
EVIDENCE_DIR="${EVIDENCE_DIR:-$REPO_ROOT/backend/evidence_store}"
CONFIRMED=""
BACKUP_DIR=""

usage() {
  echo "usage: scripts/restore.sh --yes [--database NAME] [--evidence DIR] <backup-folder>" >&2
  echo "  --yes          required: this overwrites the target database" >&2
  echo "  --database     target database (default $DB_NAME)" >&2
  echo "  --evidence     restore evidence.tar.gz into this directory" >&2
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes) CONFIRMED="yes"; shift ;;
    --database) DB_NAME="$2"; shift 2 ;;
    --evidence) EVIDENCE_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) BACKUP_DIR="$1"; shift ;;
  esac
done

if [ "$CONFIRMED" != "yes" ]; then
  echo "[restore] refused: pass --yes to overwrite database '$DB_NAME'" >&2
  exit 2
fi
if [ -z "$BACKUP_DIR" ] || [ ! -f "$BACKUP_DIR/postgres.dump" ]; then
  echo "[restore] no postgres.dump in '${BACKUP_DIR:-<none>}'" >&2
  exit 2
fi

echo "[restore] checking archive"
( cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS --quiet )

restore_postgres() {
  # An explicit POSTGRES_CONTAINER asks for the server's own pg_restore, so it
  # matches the server version instead of a newer or older host client.
  if [ -n "${POSTGRES_CONTAINER:-}" ] && command -v docker >/dev/null 2>&1; then
    docker exec -i "$CONTAINER" pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --no-privileges
  elif command -v pg_restore >/dev/null 2>&1; then
    PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_restore \
      -h "${POSTGRES_HOST:-localhost}" -p "${POSTGRES_PORT:-5432}" \
      -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --no-privileges
  elif command -v docker >/dev/null 2>&1; then
    docker exec -i "$CONTAINER" pg_restore -U "$DB_USER" -d "$DB_NAME" --clean --if-exists --no-owner --no-privileges
  else
    echo "[restore] no pg_restore and no docker: cannot restore Postgres" >&2
    exit 1
  fi
}

echo "[restore] database '$DB_NAME' from $BACKUP_DIR/postgres.dump"
restore_postgres <"$BACKUP_DIR/postgres.dump"

if [ -f "$BACKUP_DIR/evidence.tar.gz" ]; then
  echo "[restore] evidence into $EVIDENCE_DIR"
  PARENT="$(dirname "$EVIDENCE_DIR")"
  mkdir -p "$PARENT"
  tar --force-local -xzf "$BACKUP_DIR/evidence.tar.gz" -C "$PARENT"
else
  echo "[restore] no evidence archive in this backup; database only" >&2
fi

echo "[restore] done"
