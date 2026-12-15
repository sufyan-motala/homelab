#!/bin/bash
# Daily Hermes backup sidecar. Runs inside the pgvector/pgvector:pg15 image (same major as honcho-db, has pg_dumpall/tar/gzip).
# Credentials: PGPASSWORD comes from the container environment (Komodo stack env), never from this file.
# Output: /backups/hermes/<YYYY-MM-DD>/{honcho-db.sql.gz,hermes-data.tgz,SHA256SUMS}, 14 days kept.
# Status for the homelab watchdog: /status/backup-hermes.json (ok, epoch, folder, bytes). Manual run: touch /status/backup-now
set -uo pipefail
umask 077
export PGHOST=honcho-db PGUSER=honcho
DEST=/backups/hermes; SRC=/src; STATUS=/status/backup-hermes.json; TRIGGER=/status/backup-now
KEEP_DAYS=14; RUN_AT=${RUN_AT:-01:50}

status() { # ok folder bytes msg
  printf '{"ok": %s, "epoch": %s, "time": "%s", "folder": "%s", "bytes": %s, "msg": "%s"}\n' \
    "$1" "$(date +%s)" "$(date -Is)" "$2" "${3:-0}" "$4" > "$STATUS.tmp" && chown 99:100 "$STATUS.tmp" && mv "$STATUS.tmp" "$STATUS"
}
fail() { echo "BACKUP FAILED: $1" >&2; rm -rf "$TMP"; status false "" 0 "$1"; return 1; }

run_backup() {
  local day; day=$(date +%F); local D="$DEST/$day"
  [ -e "$D" ] && D="$DEST/${day}_$(date +%H%M%S)"
  TMP="$DEST/.tmp-$(basename "$D")"; rm -rf "$TMP"; mkdir -p "$TMP" || return 1
  echo "== backup start $(date -Is) -> $D"

  # (a) logical dump of honcho-db (whole cluster)
  pg_dumpall --clean 2>"$TMP/pg.err" | gzip > "$TMP/honcho-db.sql.gz"
  [ "${PIPESTATUS[0]}" -eq 0 ] || { fail "pg_dumpall honcho-db failed: $(tr '\n' ' ' < "$TMP/pg.err" | cut -c1-150)"; return 1; }
  rm -f "$TMP/pg.err"
  gzip -t "$TMP/honcho-db.sql.gz" || { fail "gzip -t honcho-db.sql.gz"; return 1; }
  local hdr; hdr=$(zcat "$TMP/honcho-db.sql.gz" 2>/dev/null | sed -n '1,5p')   # no early-exit pipe: pipefail + SIGPIPE
  case "$hdr" in *"PostgreSQL database cluster dump"*) ;; *) fail "dump header missing"; return 1;; esac
  echo "honcho-db: $(stat -c %s "$TMP/honcho-db.sql.gz") bytes, gzip -t OK"

  # (b) Hermes data dir: everything except caches/logs/work/regenerable bulk
  nice -n 19 tar -czf "$TMP/hermes-data.tgz" -C "$SRC" --anchored --warning=no-file-changed --warning=no-file-ignored \
    --exclude='./cache' --exclude='./logs' --exclude='./work' --exclude='./.cache' --exclude='./npm-global' \
    --exclude='./venvs' --exclude='./installs' --exclude='./lsp' --exclude='./runtime' --exclude='./environments' \
    --exclude='./audio_cache' --exclude='./image_cache' --exclude='./models_dev_cache.*' --exclude='./provider_models_cache.json' \
    --exclude='./home/.cache' --exclude='./home/.npm' --exclude='./home/.local' --exclude='./.pytest_cache' \
    --exclude='./profiles/*/cache' --exclude='./profiles/*/logs' --exclude='./profiles/*/work' --exclude='./profiles/*/lsp' \
    --exclude='./profiles/*/environments' --exclude='./profiles/*/models_dev_cache.*' \
    --exclude='./profiles/*/home/.cache' --exclude='./profiles/*/home/.npm' --exclude='./profiles/*/home/.local' \
    --exclude='*/__pycache__' --exclude='./gateway.sock' \
    .
  local rc=$?
  [ "$rc" -le 1 ] || { fail "tar rc=$rc"; return 1; }   # rc 1 = a file changed while reading (live data); acceptable
  tar -tzf "$TMP/hermes-data.tgz" > "$TMP/.list" || { fail "tar -tzf hermes-data.tgz"; return 1; }
  for m in ./.env ./honcho.json ./memories/MEMORY.md ./cron/jobs.json ./vault/Private/ ./skills/ ./profiles/homelab/ ./state.db; do
    grep -qxF "$m" "$TMP/.list" || { fail "missing from archive: $m"; return 1; }
  done
  echo "hermes-data: $(stat -c %s "$TMP/hermes-data.tgz") bytes, $(wc -l < "$TMP/.list") entries, required members present"
  rm -f "$TMP/.list"

  # self restore test: extract one small file to a temp dir and compare with the source
  local R; R=$(mktemp -d); tar -xzf "$TMP/hermes-data.tgz" -C "$R" ./honcho.json ./SOUL.md 2>/dev/null
  cmp -s "$R/honcho.json" "$SRC/honcho.json" && echo "restore test: honcho.json identical to source" || echo "restore test: honcho.json differs from source (changed since archive?)"
  [ -s "$R/honcho.json" ] || { rm -rf "$R"; fail "restore test: honcho.json empty"; return 1; }
  rm -rf "$R"

  (cd "$TMP" && sha256sum honcho-db.sql.gz hermes-data.tgz > SHA256SUMS)
  chown -R 99:100 "$TMP"; mv "$TMP" "$D" || { fail "rename"; return 1; }

  # retention: dated folders only, older than KEEP_DAYS
  find "$DEST" -mindepth 1 -maxdepth 1 -type d -name '20??-??-??*' -mtime +"$KEEP_DAYS" -exec rm -rf {} + 
  local bytes; bytes=$(du -sb "$D" | cut -f1)
  status true "$(basename "$D")" "$bytes" "ok"
  echo "== backup OK $(date -Is) $D $bytes bytes; kept: $(ls -1 "$DEST" | grep -c '^20')"
}

mkdir -p "$DEST"; chmod 700 "$DEST"
echo "hermes-backup up; daily at $RUN_AT, keep ${KEEP_DAYS}d"
last=""
while true; do
  now=$(date +%H:%M); today=$(date +%F)
  if [ -e "$TRIGGER" ] || { [ "$now" = "$RUN_AT" ] && [ "$last" != "$today" ]; }; then
    rm -f "$TRIGGER"; last=$today
    run_backup || echo "run failed (see above)"
  fi
  sleep 20
done
