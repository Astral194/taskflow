#!/bin/sh
set -eu

if [ "$#" -ne 2 ] || [ "$1" != "--confirm" ]; then
  echo 'Usage: restore.sh --confirm taskflow-<timestamp>-<id>.dump' >&2
  exit 2
fi
case "$2" in
  */*|*\\*) echo 'Use a filename from /backups' >&2; exit 2 ;;
  taskflow-*.dump) ;;
  *) echo 'Invalid backup filename' >&2; exit 2 ;;
esac

file="/backups/$2"
pg_restore --list "$file" > /dev/null
pg_restore --clean --if-exists --single-transaction --exit-on-error \
  --no-owner --no-acl --dbname="$PGDATABASE" "$file"
printf 'Restored %s\n' "$file"
