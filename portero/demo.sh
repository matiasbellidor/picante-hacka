#!/usr/bin/env bash
# Demo automática del portero (unos 60-90 segundos). Cuenta la historia en 5 pasos:
#   1. Levanta tienda REAL, tienda COPIA y PORTERO (solo en 127.0.0.1, puertos libres).
#   2. Un cliente normal compra  -> va a la REAL.
#   3. Llega un atacante (otra IP local: 127.0.0.2) -> va a la COPIA y solo ve datos falsos.
#   4. Su truco se vuelve una prueba -> se generan pruebas y pasan contra la REAL.
#   5. Frase de cierre.
#
# Uso (desde cualquier carpeta):
#   bash portero/demo.sh
#
# Variables opcionales:
#   VENV         entorno de Python con flask y gunicorn (por defecto <repo>/.venv)
#   DEMO_PAUSA   segundos de pausa entre pasos (por defecto 7; 0 = sin pausas)
#
# Todo se guarda en una carpeta temporal que se borra al terminar.
# Al salir (bien, con error o con Ctrl+C) se apagan las tres tiendas.

set -euo pipefail
export LC_NUMERIC=C   # pausas con punto decimal (1.2), aunque el sistema use coma

CARPETA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$CARPETA")"
cd "$REPO"

VENV="${VENV:-$REPO/.venv}"
PY="$VENV/bin/python"
PAUSA="${DEMO_PAUSA:-7}"
# Pausa corta entre visitas (proporcional a la pausa entre pasos).
PAUSA_VISITA="$(awk -v p="$PAUSA" 'BEGIN { print p / 5 }')"
PAUSA_TITULO="$(awk -v p="$PAUSA" 'BEGIN { print p / 3 }')"
HOST=127.0.0.1
IP_ATACANTE=127.0.0.2

# --- Colores ------------------------------------------------------------------------
VERDE=$'\033[1;32m'; ROJO=$'\033[1;31m'; AMARILLO=$'\033[1;33m'; CIAN=$'\033[1;36m'
NEGRITA=$'\033[1m'; GRIS=$'\033[2m'; NORMAL=$'\033[0m'

pausa() { sleep "${1:-$PAUSA}"; }

titulo() {
    local linea="════════════════════════════════════════════════════════════"
    echo
    echo "${CIAN}${linea}${NORMAL}"
    echo "${CIAN}  ${NEGRITA}$1${NORMAL}"
    echo "${CIAN}${linea}${NORMAL}"
    echo
    pausa "$PAUSA_TITULO"
}

dice() { echo "  ${NEGRITA}$*${NORMAL}"; }
gris() { echo "  ${GRIS}$*${NORMAL}"; }

# --- Revisiones previas ---------------------------------------------------------------
if [[ ! -x "$PY" ]]; then
    echo "ERROR: no encuentro Python en $PY" >&2
    echo "Creá el entorno (python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)" >&2
    echo "o indicá otro con VENV=/ruta/al/venv bash portero/demo.sh" >&2
    exit 1
fi
command -v curl >/dev/null || { echo "ERROR: falta curl" >&2; exit 1; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/demo-portero.XXXXXX")"
PIDS=()

apagar() {
    trap - EXIT INT TERM
    for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
    for pid in "${PIDS[@]}"; do wait "$pid" 2>/dev/null || true; done
    rm -rf "$TMP"
}
trap apagar EXIT
trap 'exit 130' INT TERM

# Tres puertos libres (el sistema los elige; se cierran enseguida para que los use gunicorn).
read -r P_PORTERO P_REAL P_COPIA < <("$PY" - <<'FIN'
import socket
socks = [socket.socket() for _ in range(3)]
for s in socks:
    s.bind(("127.0.0.1", 0))
print(*(s.getsockname()[1] for s in socks))
for s in socks:
    s.close()
FIN
)
PORTERO="http://$HOST:$P_PORTERO"
DECISIONES="$TMP/decisiones.jsonl"
COPIA_REG="$TMP/copia.jsonl"
azar() { "$PY" -c "import secrets; print(secrets.token_hex(32))"; }
GUNICORN=("$PY" -m gunicorn --workers 1 --worker-class gthread --threads 8 --timeout 30 --log-level warning)

# =====================================================================================
titulo "1. LEVANTAMOS LA TIENDA REAL, LA COPIA Y EL PORTERO"

"$PY" -m portero.datos_falsos "$TMP/copia.db" >/dev/null
DATABASE="$TMP/copia.db" SECRET_KEY="$(azar)" REGISTRO_ARCHIVO="$COPIA_REG" PROXIES=1 \
    "${GUNICORN[@]}" --bind "$HOST:$P_COPIA" "tienda:create_app()" >"$TMP/copia.log" 2>&1 &
PIDS+=($!)
DATABASE="$TMP/real.db" SECRET_KEY="$(azar)" REGISTRO_ARCHIVO="$TMP/real.jsonl" PROXIES=1 \
    "${GUNICORN[@]}" --bind "$HOST:$P_REAL" "tienda:create_app()" >"$TMP/real.log" 2>&1 &
PIDS+=($!)
# La demo muestra el desvío de verdad: modo ACTIVO explícito (por defecto el portero queda en sombra).
PORTERO_MODO=activo PORTERO_REAL="http://$HOST:$P_REAL" PORTERO_COPIA="http://$HOST:$P_COPIA" \
PORTERO_DECISIONES="$DECISIONES" \
    "${GUNICORN[@]}" --config "$REPO/portero/gunicorn_portero.py" --threads 16 --bind "$HOST:$P_PORTERO" "portero.portero:crear_app()" >"$TMP/portero.log" 2>&1 &
PIDS+=($!)

esperar() {
    for _ in $(seq 1 100); do
        curl -s -o /dev/null "http://$HOST:$1/" && return 0
        sleep 0.2
    done
    echo "ERROR: $2 no arrancó. Log:" >&2
    cat "$TMP/$2.log" >&2
    exit 1
}
esperar "$P_COPIA" copia; esperar "$P_REAL" real; esperar "$P_PORTERO" portero

dice "${VERDE}■ Tienda REAL${NORMAL}${NEGRITA}   http://$HOST:$P_REAL   (clientes de verdad)"
dice "${ROJO}■ Tienda COPIA${NORMAL}${NEGRITA}  http://$HOST:$P_COPIA   (datos falsos, graba todo)"
dice "${AMARILLO}■ PORTERO${NORMAL}${NEGRITA}       http://$HOST:$P_PORTERO   (todos entran por acá)"
gris "Todo en 127.0.0.1: nada queda expuesto a la red."
pausa

# --- Ayudas para las visitas ------------------------------------------------------------
# Cada visita pasa por el portero; después se lee su última decisión y se muestra adónde fue.
adonde() {
    local destino
    destino="$(tail -n 1 "$DECISIONES" | grep -o '"destino": "[a-z]*"' | cut -d'"' -f4)"
    if [[ "$destino" == real ]]; then
        echo "${VERDE}→ REAL ✔${NORMAL}"
    elif [[ "$destino" == copia ]]; then
        echo "${ROJO}→ COPIA ✘${NORMAL}"
    else
        echo "${AMARILLO}→ $destino${NORMAL}"
    fi
}

# visita "texto a mostrar" <args de curl...>   (cookies propias de cada visitante)
visita() {
    local texto="$1"; shift
    local codigo
    codigo="$(curl -s -o "$TMP/ultima.html" -w '%{http_code}' "$@")"
    # Se guarda el último token CSRF visto (la tienda lo pide en cada formulario).
    grep -o 'name="csrf" value="[^"]*"' "$TMP/ultima.html" | head -n 1 | cut -d'"' -f4 >"$TMP/csrf.nuevo" || true
    [[ -s "$TMP/csrf.nuevo" ]] && mv "$TMP/csrf.nuevo" "$TMP/csrf"
    # Relleno contando letras (no bytes), para que las tildes no desalineen.
    local relleno=$(( 40 - ${#texto} )); (( relleno < 1 )) && relleno=1
    printf "  %s%*s %s  %s\n" "$texto" "$relleno" "" "${GRIS}[$codigo]${NORMAL}" "$(adonde)"
    sleep "$PAUSA_VISITA"
}

csrf() { cat "$TMP/csrf" 2>/dev/null || true; }

CLIENTE=(-b "$TMP/cliente.txt" -c "$TMP/cliente.txt" -A "Mozilla/5.0 (X11; Linux x86_64) Firefox/120.0"
         -H "Referer: $PORTERO/")
ATACANTE=(--interface "$IP_ATACANTE" -b "$TMP/atacante.txt" -c "$TMP/atacante.txt"
          -A "Mozilla/5.0 (X11; Linux x86_64) Firefox/120.0")

# =====================================================================================
titulo "2. UN CLIENTE NORMAL COMPRA   (IP $HOST)"
INICIO=$(( $(wc -l <"$DECISIONES") + 1 ))   # lo anterior es el arranque, no el cliente

visita "Entra a crear su cuenta"            "${CLIENTE[@]}" "$PORTERO/registro"
visita "Se registra"                        "${CLIENTE[@]}" "$PORTERO/registro" \
    --data-urlencode "email=laura@correo.com" --data-urlencode "clave=Hola'#2026-mate" \
    --data-urlencode "nombre=Laura" --data-urlencode "csrf=$(csrf)"
visita "Busca \"mate\""                     "${CLIENTE[@]}" "$PORTERO/?q=mate"
visita "Mira el producto"                   "${CLIENTE[@]}" "$PORTERO/productos/2"
visita "Pone su dirección"                  "${CLIENTE[@]}" "$PORTERO/perfil/"
visita "Guarda la dirección"                "${CLIENTE[@]}" "$PORTERO/perfil/" \
    --data-urlencode "nombre=Laura" --data-urlencode "direccion=Av. Siempre Viva 742" --data-urlencode "csrf=$(csrf)"
visita "Agrega un mate al carrito"          "${CLIENTE[@]}" "$PORTERO/carrito/agregar" \
    -d "producto_id=2&cantidad=1" --data-urlencode "csrf=$(csrf)"
visita "Mira su carrito"                    "${CLIENTE[@]}" "$PORTERO/carrito/"
visita "Confirma la compra"                 "${CLIENTE[@]}" "$PORTERO/pedidos/checkout" \
    --data-urlencode "csrf=$(csrf)"
echo
REAL_CLIENTE="$(tail -n +"$INICIO" "$DECISIONES" | grep -c "\"ip\": \"$HOST\".*\"destino\": \"real\"" || true)"
TOTAL_CLIENTE="$(tail -n +"$INICIO" "$DECISIONES" | grep -c "\"ip\": \"$HOST\"" || true)"
dice "${VERDE}El cliente hizo $TOTAL_CLIENTE pasos y los $REAL_CLIENTE fueron a la tienda REAL.${NORMAL}"
dice "Su compra quedó en la base real (pedidos: $("$PY" -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('SELECT COUNT(*) FROM pedidos').fetchone()[0])" "$TMP/real.db"))."
pausa

# =====================================================================================
titulo "3. LLEGA UN ATACANTE   (IP $IP_ATACANTE)"

visita "Busca claves en /.env"              "${ATACANTE[@]}" "$PORTERO/.env"
visita "Prueba inyección: ' OR 1=1--"       "${ATACANTE[@]}" -G "$PORTERO/" --data-urlencode "q=' OR 1=1--"
visita "Intenta ver el pedido /pedidos/1"   "${ATACANTE[@]}" "$PORTERO/pedidos/1"

# Productos de la copia con reseñas ficticias: ahí el atacante "ve clientes".
PRODUCTOS="$("$PY" -c "
import sqlite3, sys
filas = sqlite3.connect(sys.argv[1]).execute(
    'SELECT producto_id FROM resenas GROUP BY producto_id ORDER BY COUNT(*) DESC, producto_id LIMIT 3').fetchall()
print(' '.join(str(f[0]) for f in filas) or '1')" "$TMP/copia.db")"
: >"$TMP/nombres.txt"
for producto in $PRODUCTOS; do
    visita "Busca clientes en reseñas (prod. $producto)" "${ATACANTE[@]}" "$PORTERO/productos/$producto"
    grep -o '<strong>[^<]*</strong> <small>' "$TMP/ultima.html" | sed 's/<strong>//; s/<\/strong> <small>//' >>"$TMP/nombres.txt" || true
done
echo
NOMBRES="$(sort -u "$TMP/nombres.txt" | paste -sd ',' | sed 's/,/, /g')"
dice "${ROJO}Todo lo del atacante fue a la COPIA.${NORMAL}"
dice "Los \"clientes\" que vio: ${ROJO}${NOMBRES:-ninguno}${NORMAL}"
EN_REAL="$("$PY" -c "
import sqlite3, sys
print(sqlite3.connect(sys.argv[1]).execute(\"SELECT COUNT(*) FROM usuarios WHERE email LIKE '%@ejemplo.invalid'\").fetchone()[0])" "$TMP/real.db")"
dice "En la base real hay ${VERDE}$EN_REAL${NORMAL}${NEGRITA} de esas personas: son ${ROJO}inventadas${NORMAL}${NEGRITA} (@ejemplo.invalid)."
dice "La compra de Laura nunca estuvo a su alcance."
pausa

# =====================================================================================
titulo "4. SU TRUCO SE VUELVE UNA PRUEBA"

mkdir -p "$TMP/pruebas"
cp "$REPO/tests/conftest.py" "$TMP/pruebas/conftest.py"
dice "Convertimos lo que hizo el atacante en pruebas automáticas:"
"$PY" -m portero.generar_pruebas --decisiones "$DECISIONES" --copia "$COPIA_REG" \
    --salida "$TMP/pruebas/test_ataques_de_la_demo.py" | sed "s|$TMP/pruebas/||; s/^/  /"
pausa 1
echo
dice "Y las corremos contra la tienda REAL:"
if "$PY" -m pytest -q -p no:cacheprovider --rootdir "$TMP/pruebas" "$TMP/pruebas" >"$TMP/pytest.txt" 2>&1; then
    grep -E "PASSED|passed|failed" "$TMP/pytest.txt" | tail -n 1 | sed "s/^/  ${VERDE}/; s/$/${NORMAL}/"
    dice "${VERDE}✔ La tienda real aguanta cada truco del atacante.${NORMAL}"
else
    sed 's/^/  /' "$TMP/pytest.txt" | tail -n 20
    dice "${ROJO}✘ Alguna prueba falló: encontramos dónde reforzar.${NORMAL}"
fi
pausa

# =====================================================================================
titulo "5. CIERRE"
echo "  ${AMARILLO}${NEGRITA}\"El ladrón cree que nos roba,${NORMAL}"
echo "  ${AMARILLO}${NEGRITA} pero nos está enseñando dónde reforzar.\"${NORMAL}"
echo
gris "(apagando real, copia y portero...)"
