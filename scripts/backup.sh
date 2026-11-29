#!/bin/sh
set -eu
umask 077

interval=${BACKUP_INTERVAL_SECONDS:-86400}
retention=${BACKUP_RETENTION_DAYS:-7}
case "$interval:$retention" in
  *[!0-9:]*) echo "Backup interval and retention must be integers" >&2; exit 2 ;;
esac
[ "$interval" -gt 0 ] && [ "$retention" -gt 0 ] || exit 2

backup() (
  set -eu
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  temp=$(mktemp /backups/.taskflow-XXXXXX)
  trap 'rm -f "$temp"' EXIT
  pg_dump --format=custom --no-owner --no-acl --file="$temp"
  pg_restore --list "$temp" > /dev/null
  suffix=${temp##*-}
  file="/backups/taskflow-$stamp-$suffix.dump"
  mv "$temp" "$file"
  find /backups -maxdepth 1 -type f -name 'taskflow-*.dump' -mmin "+$((retention * 1440))" -delete
  printf 'Backup created %s\n' "$file"
)

case "${1:-}" in
  --check)
    find /backups -maxdepth 1 -name 'taskflow-*.dump' \
      -mmin "-$((interval / 60 + 10))" -print -quit | grep -q .
    ;;
  --once) backup ;;
  "") while :; do
        # Run the backup in a separate shell so a dump failure never publishes a partial file.
        if /bin/sh "$0" --once; then
          sleep "$interval"
        else
          echo "Backup failed; retrying in 30 seconds" >&2
          sleep 30
        fi
      done ;;
  *) echo "Usage: backup.sh [--once|--check]" >&2; exit 2 ;;
esac
