#!/usr/bin/env bash
# Ciclo completo del AI trader (SOLO paper trading), para las tareas programadas.
#   review → scan → compartir con oveja-negra → metrics → commit + push
# Imprime al final un RESUMEN corto. Sale con código 0 si todo fue bien, 1 si algo falló
# (en ese caso el resumen dice qué). Nunca ejecuta `seed` ni toca config.toml.
#
# Uso:  bash ai-trader/scripts/ciclo.sh
# Variables opcionales: OVEJA_DIR (clon de oveja-negra, por defecto ../oveja-negra junto a phi.bet)
set -uo pipefail

RAMA=claude/gallant-shannon-s2hcnq
PHI=$(cd "$(dirname "$0")/../.." && pwd)
OVEJA=${OVEJA_DIR:-$(dirname "$PHI")/oveja-negra}
DB=data/live/memtrader.db
# En git se guarda comprimida (GitHub no acepta archivos de más de 100 MB); el .db es la copia de trabajo
DBGZ=$DB.gz
TMP=$(mktemp -d)
FIRMA=$'\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\nClaude-Session: https://claude.ai/code/session_019FwpA5iRCmSZF2f2vbBwwx'
ERRORES=()

mt() { (cd "$PHI/ai-trader" && python -m memtrader --db "$DB" "$@"); }

# Reintenta una vez tras 30 s (APIs con 429/5xx). Guarda la salida en $TMP/$1.txt
con_reintento() {
  local nombre=$1; shift
  if mt "$@" >"$TMP/$nombre.txt" 2>&1; then return 0; fi
  sleep 30
  mt "$@" >"$TMP/$nombre.txt" 2>&1
}

# push con hasta 3 intentos; si el remoto avanzó, merge quedándose con la versión local del .db
empujar() {
  local dir=$1 rama=$2 archivo=$3
  for _ in 1 2 3; do
    git -C "$dir" push -q origin "$rama" 2>"$TMP/push.txt" && return 0
    git -C "$dir" pull -q --no-rebase origin "$rama" 2>>"$TMP/push.txt" || {
      git -C "$dir" checkout --ours -- "$archivo" && git -C "$dir" add "$archivo" &&
        git -C "$dir" commit -q --no-edit
    }
  done
  return 1
}

# 1. Traer lo último de phi.bet
cd "$PHI"
git fetch -q origin "$RAMA" && git checkout -q "$RAMA" && git pull -q --ff-only origin "$RAMA" ||
  ERRORES+=("pull de phi.bet falló")
# Descomprimir si no hay copia de trabajo o si la del repo es más nueva
if [ -f "ai-trader/$DBGZ" ] && { [ ! -f "ai-trader/$DB" ] || [ "ai-trader/$DBGZ" -nt "ai-trader/$DB" ]; }; then
  gzip -dc "ai-trader/$DBGZ" >"ai-trader/$DB.tmp" && mv "ai-trader/$DB.tmp" "ai-trader/$DB" ||
    ERRORES+=("no se pudo descomprimir $DBGZ")
fi

# 2-3. review y scan (si una API falla del todo dos veces, se para sin commit)
con_reintento review review || { ERRORES+=("review falló: $(tail -1 "$TMP/review.txt")"); }
if [ ${#ERRORES[@]} -eq 0 ]; then
  con_reintento scan scan --source todas --limit 30 || ERRORES+=("scan falló: $(tail -1 "$TMP/scan.txt")")
fi
if [ ${#ERRORES[@]} -gt 0 ]; then
  echo "RESUMEN: ciclo PARADO sin commit."; printf -- '- %s\n' "${ERRORES[@]}"; exit 1
fi

# 4. Compartir con amigos (oveja-negra, solo compartido/mi-oveja.jsonl)
COMP=""
if [ -d "$OVEJA/.git" ]; then
  git -C "$OVEJA" checkout -q main && git -C "$OVEJA" pull -q --no-rebase origin main 2>/dev/null ||
    ERRORES+=("pull de oveja-negra falló")
  mt export-memories --out "$OVEJA/compartido/mi-oveja.jsonl" --alias "mi oveja" >"$TMP/export.txt" 2>&1
  mt import-memories "$OVEJA"/compartido/*.jsonl >"$TMP/import.txt" 2>&1
  if [ -n "$(git -C "$OVEJA" status --porcelain compartido/mi-oveja.jsonl)" ]; then
    git -C "$OVEJA" add compartido/mi-oveja.jsonl &&
      git -C "$OVEJA" commit -q -m "Actualizar recuerdos de mi oveja$FIRMA" &&
      { empujar "$OVEJA" main compartido/mi-oveja.jsonl || ERRORES+=("push a oveja-negra falló"); }
  fi
  COMP="$(cat "$TMP/export.txt") | $(sed 's#.*/compartido/##' "$TMP/import.txt" | tr '\n' ' ')"
else
  COMP="SIN COMPARTIR: no existe el clon $OVEJA (hay que añadir oveja-negra a la sesión)."
  ERRORES+=("$COMP")
fi

# 5. Métricas y datos del panel en vivo (los sube la tarea programada al artifact)
VOTOS=${VOTOS_DIR:-/tmp/oveja-votos}
if [ -d "$VOTOS" ]; then mt import-votes "$VOTOS" >"$TMP/votos.txt" 2>&1 || ERRORES+=("no se pudieron importar los votos"); fi
mt metrics >"$TMP/metrics.txt" 2>&1
PANEL=${PANEL_OUT:-$PHI/ai-trader/data/live/panel.json}
mt panel --out "$PANEL" >/dev/null 2>&1 || ERRORES+=("no se pudo generar el panel")

# 6. Guardar la memoria en phi.bet (comprimida; -n para que el .gz no cambie si la BD no cambia)
gzip -9 -n -c "ai-trader/$DB" >"ai-trader/$DBGZ.tmp" && mv "ai-trader/$DBGZ.tmp" "ai-trader/$DBGZ" ||
  ERRORES+=("no se pudo comprimir la BD")
if [ -n "$(git status --porcelain "ai-trader/$DBGZ")" ]; then
  git add "ai-trader/$DBGZ" && git commit -q -m "Actualizar memoria real (escaneo programado)$FIRMA" &&
    { empujar "$PHI" "$RAMA" "ai-trader/$DBGZ" || ERRORES+=("push a phi.bet falló: $(tail -1 "$TMP/push.txt")"); }
fi

# 7. Resumen
S="$TMP/scan.txt"
echo "RESUMEN ($(date -u +%FT%H:%MZ))"
grep -E "^Observaciones" "$TMP/review.txt" | tr '\n' ' '; echo
grep -h "^Cerrada en papel" "$TMP/review.txt" || true
grep -E "candidatos reales|^Memoria:" "$S" | tr '\n' ' '; echo
grep -E "se salta|falló" "$S" | sed 's/^ *//' | sort | uniq -c | head -5 || true
echo "Decisiones: $(grep -oE '^(PAPER_BUY|WATCH|SKIP)' "$S" | sort | uniq -c | awk '{printf "%s=%s ", $2, $1}')"
echo "Flags: $(grep -oE 'liquidez [0-9,]+\$ < |insiders|cuchillo|holders [0-9]+ <|top10|presión vendedora|LP' "$S" |
  sed -E 's/[0-9,]+//g; s/\$ <//; s/ <//; s/ +$//' | sort | uniq -c | sort -rn | head -5 | awk '{c=$1; $1=""; printf "%s(%s) ", substr($0,2), c}')"
grep -E "^(PAPER_BUY|WATCH)" "$S" || true
if grep -qE "^PAPER_BUY|sombra v2: PAPER_BUY" "$S"; then echo "COMPRA EN PAPEL: $(grep -E "^PAPER_BUY|sombra v2: PAPER_BUY" "$S" | sed "s/^ *//" | tr "\n" ";")"; fi
echo "Compartir: $COMP"
grep -E "^==|Decisiones|Operaciones cerradas|PnL total|Bankroll" "$TMP/metrics.txt"
echo "Panel: $PANEL $(cat "$TMP/votos.txt" 2>/dev/null)"
echo "Git: phi.bet $(git status -sb | head -1 | sed 's/## //') | oveja-negra $(git -C "$OVEJA" status -sb 2>/dev/null | head -1 | sed 's/## //')"
if [ ${#ERRORES[@]} -gt 0 ]; then echo "ERRORES:"; printf -- '- %s\n' "${ERRORES[@]}"; exit 1; fi
rm -rf "$TMP"
