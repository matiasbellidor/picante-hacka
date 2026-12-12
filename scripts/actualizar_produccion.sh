#!/usr/bin/env bash
# Actualiza la tienda publicada a una rama o commit y VERIFICA que quedó la versión nueva.
#
# Uso:
#   scripts/actualizar_produccion.sh [rama-o-commit] [carpeta-destino]
#   scripts/actualizar_produccion.sh                       # origin/main en ~/tienda-online
#   PAGO_SIMULADO=1 scripts/actualizar_produccion.sh origin/main
#
# Qué hace:
#   1. Trae lo último de origin y copia EXACTAMENTE ese commit (git archive) al destino.
#      Nunca copia la base de datos ni secretos.env (no están en git) y antes de tocar
#      nada guarda una copia de la base.
#   2. Reinicia gunicorn en 127.0.0.1:8000 con las variables de producción
#      (PROXIES=1, COOKIE_SEGURA=1, PAGO_SIMULADO=0 salvo que se pida otra cosa).
#   3. Corre scripts/verificar_despliegue.py contra http://127.0.0.1:8000.
#      Si algo falla, avisa fuerte y sale con código 1.
#
# Variables opcionales:
#   PAGO_SIMULADO  0 (por defecto) o 1 para prender la pasarela de prueba.
#   VENV_BIN       carpeta bin del entorno virtual con gunicorn.
#   REPO           repositorio de donde se copia (por defecto, el de este script).
#
# Por qué: el informe de Faraday mostró "deployment drift": los arreglos estaban en
# main pero la tienda online corría una versión vieja. Este script deja anotado qué
# commit quedó publicado (archivo VERSION_PUBLICADA) y lo comprueba desde afuera.

set -euo pipefail

REF="${1:-origin/main}"
DIR="${2:-$HOME/tienda-online}"
REPO="${REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
VENV_BIN="${VENV_BIN:-/tmp/claude-1000/s/898405539349/scratchpad/venv-tienda/.venv/bin}"
PAGO_SIMULADO="${PAGO_SIMULADO:-0}"
PUERTO=8000
URL="http://127.0.0.1:$PUERTO"
PIDFILE="$DIR/gunicorn.pid"

alerta() {
  echo
  echo "############################################################"
  echo "##  ❌ ATENCIÓN: $1"
  echo "############################################################"
  echo
}

# --- 0. Revisiones antes de tocar nada ---------------------------------------
if [[ "$PAGO_SIMULADO" != "0" && "$PAGO_SIMULADO" != "1" ]]; then
  alerta "PAGO_SIMULADO tiene que ser 0 o 1 (vino '$PAGO_SIMULADO')."; exit 1
fi
if [[ ! -x "$VENV_BIN/gunicorn" ]]; then
  alerta "No encuentro gunicorn en $VENV_BIN (configurá VENV_BIN)."; exit 1
fi
if [[ ! -d "$DIR" ]]; then
  alerta "La carpeta destino $DIR no existe."; exit 1
fi
if [[ ! -f "$DIR/secretos.env" ]]; then
  alerta "Falta $DIR/secretos.env (SECRET_KEY y PAGO_SECRETO). No se actualiza."; exit 1
fi

cd "$REPO"
git fetch -q origin
COMMIT="$(git rev-parse --verify "${REF}^{commit}")" || { alerta "No existe la rama o commit '$REF'."; exit 1; }
echo "Publicando $REF -> $(git log -1 --oneline "$COMMIT")"
echo "Destino: $DIR"

# --- 1. Copia del código -------------------------------------------------------
# Antes de tocar nada se revisa que el commit tenga la tienda y el verificador.
for archivo in tienda/__init__.py scripts/verificar_despliegue.py; do
  git cat-file -e "$COMMIT:$archivo" 2>/dev/null || { alerta "El commit $COMMIT no tiene $archivo. No se actualiza."; exit 1; }
done

if [[ -f "$DIR/tienda.db" ]]; then
  COPIA="$DIR/tienda.db.antes-$(date +%Y%m%d-%H%M%S)"
  cp -p "$DIR/tienda.db" "$COPIA"
  echo "Copia de la base: $COPIA"
fi
# Por las dudas: nunca pisar la base ni los secretos aunque alguien los suba a git.
git archive "$COMMIT" | tar -x -C "$DIR" --exclude=secretos.env --exclude='*.db'
echo "$COMMIT" > "$DIR/VERSION_PUBLICADA"

# --- 2. Reinicio de gunicorn (solo el de la tienda, puerto 8000) ---------------
cd "$DIR"
set -a
# shellcheck disable=SC1091
source "$DIR/secretos.env"
set +a
if [[ -z "${SECRET_KEY:-}" || -z "${PAGO_SECRETO:-}" ]]; then
  alerta "secretos.env no define SECRET_KEY y PAGO_SECRETO. No se reinicia."; exit 1
fi
export DATABASE="$DIR/tienda.db" REGISTRO_ARCHIVO="$DIR/registro.jsonl"
export PROXIES=1 COOKIE_SEGURA=1 PAGO_SIMULADO

if [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  kill "$(cat "$PIDFILE")"
else
  pkill -f "gunicorn --bind 127.0.0.1:$PUERTO" || true
fi
for _ in $(seq 1 20); do
  ss -ltn 2>/dev/null | grep -q "127.0.0.1:$PUERTO " || break
  sleep 0.5
done

nohup "$VENV_BIN/gunicorn" --bind "127.0.0.1:$PUERTO" --workers 1 --threads 8 --pid "$PIDFILE" \
  "tienda:create_app()" > gunicorn.log 2>&1 &

for _ in $(seq 1 20); do
  curl -s -o /dev/null "$URL/" && break
  sleep 0.5
done

# --- 3. Verificación -------------------------------------------------------------
echo
if "$VENV_BIN/python" "$DIR/scripts/verificar_despliegue.py" "$URL"; then
  echo
  echo "✅ Tienda actualizada y verificada: $(git -C "$REPO" log -1 --oneline "$COMMIT")"
  echo "   PAGO_SIMULADO=$PAGO_SIMULADO"
else
  alerta "LA TIENDA PUBLICADA NO PASÓ LA VERIFICACIÓN. Revisá $DIR/gunicorn.log YA."
  exit 1
fi
