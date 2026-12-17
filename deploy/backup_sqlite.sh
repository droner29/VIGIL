#!/usr/bin/env bash
set -euo pipefail

DB_PATH="${1:-/opt/vigil/data/vigil.db}"
BACKUP_DIR="${2:-/opt/vigil/data/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"

TMP_BAK="$BACKUP_DIR/vigil-$STAMP.db"
sqlite3 "$DB_PATH" ".backup '$TMP_BAK'"
gzip -9 "$TMP_BAK"

# Optional symmetric GPG encryption when BACKUP_PASSPHRASE is set in environment
if [[ -n "${BACKUP_PASSPHRASE:-}" ]]; then
  gpg --batch --yes --passphrase-fd 0 -c "$TMP_BAK.gz" <<< "$BACKUP_PASSPHRASE"
  rm -f "$TMP_BAK.gz"
fi

# Keep last 14 backups
ls -tp "$BACKUP_DIR" | grep -E '^vigil-.*\.(gz|gpg)$' | tail -n +15 | xargs -r -I {} rm -- "$BACKUP_DIR/{}"
echo "Backup written cleanly in $BACKUP_DIR ($STAMP)"

