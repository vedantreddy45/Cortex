#!/bin/sh
# Only publish a dump after pg_restore can read its archive. Preserve the last seven.
set -eu
umask 077
cd /snapshots
while :; do
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  tmp="cortex-$stamp.partial"
  if pg_dump --format=custom --file="$tmp" && pg_restore --file=/dev/null "$tmp"; then
    mv "$tmp" "cortex-$stamp.dump"
    count=0
    for f in $(ls -r cortex-????????T??????Z.dump); do
      count=$((count + 1))
      if [ "$count" -gt 7 ]; then unlink "$f"; fi
    done
    sleep "${CORTEX_BACKUP_INTERVAL:-86400}"
  else
    echo "PostgreSQL snapshot failed. Retrying in five minutes." >&2
    if [ -f "$tmp" ]; then unlink "$tmp"; fi
    sleep 300
  fi
done
