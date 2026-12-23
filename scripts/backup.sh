#!/usr/bin/env bash
# Copia de seguridad de la base de datos de Megu (PostgreSQL o SQLite). Uso: scripts/backup.sh [directorio]
# Conserva las 14 copias más recientes. Pensado para cron (ver docs/DEPLOY.md).
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; [ -f .env ] && . ./.env; set +a
OUT="${1:-backups}"; mkdir -p "$OUT"
STAMP="$(date +%Y%m%d-%H%M%S)"
URL="${DATABASE_URL:-sqlite:///megu.db}"
case "$URL" in
  postgres*)
    # pg_dump no entiende el sufijo +asyncpg; la URL de .env es la clásica postgresql://
    pg_dump "$URL" | gzip > "$OUT/megu-$STAMP.sql.gz" ;;
  sqlite:///*)
    SRC="${URL#sqlite:///}"
    # API de copia en caliente de SQLite (segura con el bot en marcha); no requiere el binario sqlite3
    python3 - "$SRC" "$OUT/megu-$STAMP.db" <<'PY'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
dst.close(); src.close()
PY
    ;;
  *) echo "DATABASE_URL no soportada: $URL" >&2; exit 1 ;;
esac
ls -1t "$OUT"/megu-* 2>/dev/null | tail -n +15 | xargs -r rm --
echo "Copia creada en $OUT (stamp $STAMP)"
