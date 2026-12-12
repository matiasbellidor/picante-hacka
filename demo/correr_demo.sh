#!/usr/bin/env bash
# Demo "cerrar sesión no cerraba la sesión".
#
# Levanta DOS tiendas locales (solo en 127.0.0.1):
#   - VIEJA  (commit 9c4fb63, antes del arreglo) en el puerto 18901
#   - ACTUAL (este checkout)                     en el puerto 18902
# corre demo/ataque_cookie.py contra las dos y las apaga al final.
#
# Uso:  bash demo/correr_demo.sh
# Variables opcionales:
#   VENV              venv con flask y gunicorn (por defecto .venv del repo)
#   DEMO_TMP          carpeta para los archivos temporales (por defecto una nueva con mktemp)
#   DEMO_PUERTO_VIEJO puerto de la tienda vieja (por defecto 18901)
#   DEMO_PUERTO_NUEVO puerto de la tienda actual (por defecto 18902)
#   DEMO_SIN_PAUSA=1  no pausa entre pasos (para correr sin interacción, ej. CI)
set -euo pipefail

COMMIT_VIEJO="9c4fb63"
PUERTO_VIEJO="${DEMO_PUERTO_VIEJO:-18901}"
PUERTO_NUEVO="${DEMO_PUERTO_NUEVO:-18902}"

# Colores ANSI (se desactivan solos si la salida no es una terminal).
if [[ -t 1 ]]; then
    ROJO=$'\033[1;31m'
    VERDE=$'\033[1;32m'
    SIN_COLOR=$'\033[0m'
else
    ROJO=""
    VERDE=""
    SIN_COLOR=""
fi

pausa() {  # pausa MENSAJE
    if [[ "${DEMO_SIN_PAUSA:-}" == "1" ]]; then
        return 0
    fi
    read -r -p "${1:-Apretá Enter para seguir...}" _ || true
}

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${VENV:-$REPO/.venv}"
TMP="${DEMO_TMP:-$(mktemp -d)}"
mkdir -p "$TMP"
TMP="$(mktemp -d "$TMP/demo-XXXXXX")"   # carpeta propia: se borra entera al final

PIDS=()
limpiar() {
    for pid in "${PIDS[@]}"; do
        kill "$pid" 2>/dev/null || true
    done
    for pid in "${PIDS[@]}"; do
        wait "$pid" 2>/dev/null || true
    done
    rm -rf "$TMP"
}
trap limpiar EXIT INT TERM

if [[ ! -x "$VENV/bin/gunicorn" ]]; then
    echo "No encuentro gunicorn en $VENV (poné VENV=/ruta/al/venv)" >&2
    exit 1
fi

# Copia de la versión vieja, sacada de git (no toca este checkout).
mkdir -p "$TMP/vieja"
git -C "$REPO" archive "$COMMIT_VIEJO" | tar -x -C "$TMP/vieja"

levantar() {  # levantar NOMBRE CARPETA PUERTO
    local nombre="$1" carpeta="$2" puerto="$3"
    mkdir -p "$TMP/$nombre"
    # Se usa el gunicorn.conf.py de este checkout, pero --bind (línea de comandos) le gana:
    # la tienda escucha SOLO en 127.0.0.1, nunca en la red.
    env DATABASE="$TMP/$nombre/tienda.db" \
        REGISTRO_ARCHIVO="$TMP/$nombre/registro.jsonl" \
        SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
        PAGO_SIMULADO=1 \
        "$VENV/bin/gunicorn" --config "$REPO/gunicorn.conf.py" \
            --bind "127.0.0.1:$puerto" --chdir "$carpeta" \
            --access-logfile /dev/null --error-logfile "$TMP/$nombre/gunicorn.log" \
            "tienda:create_app()" >"$TMP/$nombre/salida.log" 2>&1 &
    PIDS+=("$!")
}

esperar() {  # esperar PUERTO
    for _ in $(seq 1 50); do
        if curl -s --max-time 3 -o /dev/null "http://127.0.0.1:$1/"; then
            return 0
        fi
        sleep 0.2
    done
    echo "La tienda del puerto $1 no arrancó. Log:" >&2
    cat "$TMP"/*/gunicorn.log >&2 || true
    exit 1
}

echo "Levantando la tienda VIEJA ($COMMIT_VIEJO) en 127.0.0.1:$PUERTO_VIEJO y la ACTUAL en 127.0.0.1:$PUERTO_NUEVO..."
levantar vieja "$TMP/vieja" "$PUERTO_VIEJO"
levantar actual "$REPO" "$PUERTO_NUEVO"
esperar "$PUERTO_VIEJO"
esperar "$PUERTO_NUEVO"

# Resalta VULNERABLE en rojo y PROTEGIDO en verde en la salida del ataque,
# sin tocar demo/ataque_cookie.py.
colorear() {
    sed -E "s/(VULNERABLE)/${ROJO}\1${SIN_COLOR}/g; s/(PROTEGIDO)/${VERDE}\1${SIN_COLOR}/g"
}

pausa "Apretá Enter para atacar la tienda VIEJA..."
echo
echo "############  1) TIENDA VIEJA (antes del arreglo)  ############"
python3 "$REPO/demo/ataque_cookie.py" "http://127.0.0.1:$PUERTO_VIEJO" 2>&1 | colorear || true

pausa "Apretá Enter para atacar la tienda ACTUAL..."
echo "############  2) TIENDA ACTUAL (con el arreglo)  ############"
python3 "$REPO/demo/ataque_cookie.py" "http://127.0.0.1:$PUERTO_NUEVO" 2>&1 | colorear || true

pausa "Apretá Enter para apagar las tiendas y terminar..."
echo "Apagando las dos tiendas..."
