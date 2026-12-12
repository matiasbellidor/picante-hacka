#!/usr/bin/env bash
# Levanta todo en la compu, SOLO en 127.0.0.1 (nada queda expuesto a la red):
#   tienda REAL  -> 127.0.0.1:9001
#   tienda COPIA -> 127.0.0.1:9002  (base con datos falsos)
#   PORTERO      -> 127.0.0.1:9000  (entrada única: los visitantes entran acá)
# Ctrl+C (o cerrar la terminal) apaga los tres.
#
# Variables opcionales:
#   PYTHON                 python a usar (por defecto python3; tiene que tener flask y gunicorn)
#   PORTERO_LISTA_BLANCA   IPs que nunca se desvían, ej. "127.0.0.1,10.0.0.5"
#   DATABASE_REAL          base de la tienda real (por defecto instance/tienda.db)
#   SECRET_KEY             clave de la tienda real (por defecto una al azar)
#   PORTERO_MEMORIA        archivo de marcas (por defecto portero/marcadas.db; vacío = solo RAM)
#   PORTERO_MODO           activo (por defecto acá: desvía a la copia) o sombra (anota pero NO desvía)

set -euo pipefail

CARPETA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RAIZ="$(dirname "$CARPETA")"
cd "$RAIZ"

PY="${PYTHON:-python3}"
HOST=127.0.0.1
PUERTO_PORTERO=9000
PUERTO_REAL=9001
PUERTO_COPIA=9002

# Que no haya nada escuchando ya en esos puertos (no se mata nada ajeno).
for puerto in $PUERTO_PORTERO $PUERTO_REAL $PUERTO_COPIA; do
    if "$PY" -c "import socket,sys; s=socket.socket(); sys.exit(s.connect_ex(('$HOST', $puerto)) != 0)"; then
        echo "ERROR: el puerto $puerto ya está en uso. Cerrá lo que lo usa y probá de nuevo." >&2
        exit 1
    fi
done

azar() { "$PY" -c "import secrets; print(secrets.token_hex(32))"; }

PIDS=()
apagar() {
    trap - EXIT INT TERM
    echo
    echo "Apagando portero, real y copia..."
    for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
    wait 2>/dev/null || true
}
trap apagar EXIT INT TERM

# Opciones comunes de gunicorn. --bind en la línea de comandos manda sobre gunicorn.conf.py.
GUNICORN=("$PY" -m gunicorn --workers 1 --worker-class gthread --threads 8 --timeout 30 --log-level warning)

BASE_REAL="${DATABASE_REAL:-$RAIZ/instance/tienda.db}"

# 1) Copia: base aparte, sembrada con datos ficticios (y los productos de la real), otra
#    clave y otro registro. El vigía de canarios anota en canarios.jsonl si se muestra uno.
"$PY" -m portero.datos_falsos "$CARPETA/copia.db" --real "$BASE_REAL"
DATABASE="$CARPETA/copia.db" \
SECRET_KEY="$(azar)" \
REGISTRO_ARCHIVO="$CARPETA/copia.jsonl" \
CANARIOS_ARCHIVO="$CARPETA/canarios.jsonl" \
PROXIES=1 \
    "${GUNICORN[@]}" --bind "$HOST:$PUERTO_COPIA" "portero.canarios:crear_copia()" &
PIDS+=($!)

# 2) Real: su propia base y su propia clave. El vigía anota "canario_robado" si llega
#    un dato que solo existe en la copia (ver canarios.py).
DATABASE="$BASE_REAL" \
SECRET_KEY="${SECRET_KEY:-$(azar)}" \
CANARIOS_ARCHIVO="$CARPETA/canarios.jsonl" \
PROXIES=1 \
    "${GUNICORN[@]}" --bind "$HOST:$PUERTO_REAL" "portero.canarios:crear_real()" &
PIDS+=($!)

# 3) Portero adelante de las dos. Usa su propia configuración de gunicorn (no le cree a
#    headers X-Forwarded-* de nadie y corta conexiones lentas): ver gunicorn_portero.py.
# En local se prueba en modo ACTIVO (desvía) salvo que se pida otra cosa; online, publicar.sh arranca en sombra.
PORTERO_REAL="http://$HOST:$PUERTO_REAL" \
PORTERO_COPIA="http://$HOST:$PUERTO_COPIA" \
PORTERO_MEMORIA="${PORTERO_MEMORIA-$CARPETA/marcadas.db}" \
PORTERO_MODO="${PORTERO_MODO:-activo}" \
    "${GUNICORN[@]}" --config "$CARPETA/gunicorn_portero.py" --threads 16 \
    --bind "$HOST:$PUERTO_PORTERO" "portero.portero:crear_app()" &
PIDS+=($!)

echo "Listo:"
echo "  portero  http://$HOST:$PUERTO_PORTERO   <- entrar por acá"
echo "  real     http://$HOST:$PUERTO_REAL"
echo "  copia    http://$HOST:$PUERTO_COPIA"
echo "  lista blanca: ${PORTERO_LISTA_BLANCA:-(vacía)}"
echo "  modo: ${PORTERO_MODO:-activo}   (activo = desvía a la copia; PORTERO_MODO=sombra para solo anotar)"
echo "Decisiones: $CARPETA/decisiones.jsonl   Ataques en la copia: $CARPETA/copia.jsonl"
echo "Ctrl+C para apagar todo."

# Si cualquiera de los tres se cae, se apaga todo (wait -n espera al primero que termine).
wait -n
