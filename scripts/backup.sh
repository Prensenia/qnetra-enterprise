#!/usr/bin/env bash
# Timestamped backup of Postgres and the evidence volume.
#
# The dump and the evidence archive are written outside the repo, because a
# backup inside the working tree is one `git clean` away from being the only
# copy. pg_dump is used from PATH when the host has it; otherwise the running
# Compose container is asked to dump, which is the normal developer case.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
# Default sits beside the repo checkout, never inside it.
BACKUP_ROOT="${BACKUP_ROOT:-$(cd "$REPO_ROOT/.." && pwd)/qnetra-backups}"
BACKUP_DIR="$BACKUP_ROOT/$STAMP"
EVIDENCE_DIR="${EVIDENCE_DIR:-$REPO_ROOT/backend/evidence_store}"
DB_NAME="${POSTGRES_DB:-qnetra_enterprise}"
DB_USER="${POSTGRES_USER:-qnetra_admin}"
COMPOSE_FILE="${COMPOSE_FILE:-$REPO_ROOT/docker-compose.yml}"
CONTAINER="${POSTGRES_CONTAINER:-q-netra-postgres-1}"

mkdir -p "$BACKUP_DIR"
echo "[backup] writing $BACKUP_DIR"

# One path for both hosts: a local pg_dump, or the Compose service.
dump_postgres() {
  # An explicit POSTGRES_CONTAINER asks for the server's own pg_dump, so a newer
  # host client cannot write settings that the server refuses on restore.
  if [ -n "${POSTGRES_CONTAINER:-}" ] && command -v docker >/dev/null 2>&1; then
    docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom --no-owner
  elif command -v pg_dump >/dev/null 2>&1; then
    PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump \
      -h "${POSTGRES_HOST:-localhost}" -p "${POSTGRES_PORT:-5432}" \
      -U "$DB_USER" -d "$DB_NAME" --format=custom --no-owner
  elif command -v docker >/dev/null 2>&1; then
    docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom --no-owner
  else
    echo "[backup] no pg_dump and no docker: cannot dump Postgres" >&2
    exit 1
  fi
}

dump_postgres >"$BACKUP_DIR/postgres.dump"
echo "[backup] database dump: $(du -h "$BACKUP_DIR/postgres.dump" | cut -f1)"

if [ -d "$EVIDENCE_DIR" ]; then
  # Git Bash hands tar a POSIX path; tar reads "C:" as a remote host, so the
  # -C argument is converted to a Windows path when cygpath exists.
  PARENT="$(dirname "$EVIDENCE_DIR")"
  if command -v cygpath >/dev/null 2>&1; then PARENT="$(cygpath -w "$PARENT")"; fi
  # --force-local stops GNU tar from reading a Windows drive letter as a host.
  tar --force-local -czf "$BACKUP_DIR/evidence.tar.gz" -C "$PARENT" "$(basename "$EVIDENCE_DIR")"
  echo "[backup] evidence archive: $(du -h "$BACKUP_DIR/evidence.tar.gz" | cut -f1)"
else
  echo "[backup] evidence directory not present, no archive written" >&2
fi

# A restore needs to know which files belong together and whether they arrived
# intact, so every artifact gets a checksum beside it.
( cd "$BACKUP_DIR" && sha256sum ./* >SHA256SUMS )
echo "[backup] done: $BACKUP_DIR"
