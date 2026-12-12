# Configuración y funciones que usan publicar.sh y volver_atras.sh.
# No se corre solo: lo cargan los otros dos con "source".
#
# Todo se puede cambiar con variables de entorno (sirve para ensayar con puertos y
# carpetas de prueba sin tocar producción). Ver PUBLICAR.md.

HOST=127.0.0.1

# Dónde está cada cosa.
REPO="${REPO:-$HOME/picante-hacka}"            # repo de donde se toma el código
RAMA="${RAMA:-main}"                           # rama (o commit) a publicar
DIR_PROD="${DIR_PROD:-$HOME/tienda-online}"    # producción actual: base, secretos, registro
DIR_NUEVO="${DIR_NUEVO:-$HOME/tienda-portero}" # código nuevo, base de la copia, logs, PIDs
# Python con flask y gunicorn (el mismo que usa producción hoy).
PY="${PY:-/tmp/claude-1000/s/898405539349/scratchpad/venv-tienda/.venv/bin/python}"

# Archivos de producción (se usan tal cual, no se copian).
BASE_PROD="${BASE_PROD:-$DIR_PROD/tienda.db}"
SECRETOS_PROD="${SECRETOS_PROD:-$DIR_PROD/secretos.env}"
REGISTRO_PROD="${REGISTRO_PROD:-$DIR_PROD/registro.jsonl}"

# Puertos. El túnel de Cloudflare apunta a PUERTO_PUBLICO.
PUERTO_PUBLICO="${PUERTO_PUBLICO:-8000}"
PUERTO_PORTERO="${PUERTO_PORTERO:-9100}"
PUERTO_REAL="${PUERTO_REAL:-9101}"
PUERTO_COPIA="${PUERTO_COPIA:-9102}"

# Pasarela de prueba (función 6 del enunciado). Ver PUBLICAR.md.
PAGO_SIMULADO="${PAGO_SIMULADO:-1}"
# IPs o redes que nunca se desvían a la copia (vacía por defecto). Si no se pasa,
# se usa la última con la que se arrancó el portero (queda en $DIR_NUEVO/lista_blanca.txt).
if [[ -z "${PORTERO_LISTA_BLANCA+x}" && -f "$DIR_NUEVO/lista_blanca.txt" ]]; then
    PORTERO_LISTA_BLANCA="$(cat "$DIR_NUEVO/lista_blanca.txt")"
fi
PORTERO_LISTA_BLANCA="${PORTERO_LISTA_BLANCA:-}"

APP="$DIR_NUEVO/app"          # código de la tienda real + portero
APP_COPIA="$DIR_NUEVO/copia"  # el mismo código, aparte (sus subidas no se mezclan con la real)
LOGS="$DIR_NUEVO/logs"
PIDS="$DIR_NUEVO/pids"

ok()    { echo "  [OK] $*"; }
aviso() { echo "  [!]  $*"; }
error() { echo "ERROR: $*" >&2; exit 1; }
ahora_ms() { date +%s%3N; }

# Código HTTP de una URL local (000 si no responde). Nunca sale de la compu.
codigo() { curl -s -o /dev/null -m 5 -w '%{http_code}' "$1" 2>/dev/null || true; }

# PIDs de los procesos que escuchan en HOST:puerto.
pids_en_puerto() {
    ss -Hltnp "sport = :$1" 2>/dev/null | grep -F "$HOST:$1 " | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u || true
}

# ¿Hay algo escuchando en HOST:puerto?
escucha() { ss -Hltn "sport = :$1" 2>/dev/null | grep -qF "$HOST:$1 "; }

# Del grupo de PIDs de gunicorn, el "master" (el que no es hijo de otro del grupo).
master_de() {
    local todos=" $* " pid padre
    for pid in "$@"; do
        padre="$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')"
        [[ "$todos" == *" $padre "* ]] || { echo "$pid"; return; }
    done
}

# Espera (de a 0,1 s) a que el puerto quede libre. Devuelve 1 si pasan $2 segundos.
esperar_libre() {
    local puerto="$1" limite=$(( $2 * 10 )) i=0
    while escucha "$puerto"; do
        (( i++ >= limite )) && return 1
        sleep 0.1
    done
}

# Espera (de a 0,1 s) a que la URL responda 200. Devuelve 1 si pasan $2 segundos.
esperar_200() {
    local url="$1" limite=$(( $2 * 10 )) i=0
    until [[ "$(codigo "$url")" == 200 ]]; do
        (( i++ >= limite )) && return 1
        sleep 0.1
    done
}

# PID guardado de uno de nuestros procesos, si sigue vivo.
pid_vivo() {
    local archivo="$PIDS/$1.pid" pid
    [[ -f "$archivo" ]] || return 1
    pid="$(cat "$archivo")"
    kill -0 "$pid" 2>/dev/null && echo "$pid"
}

# Apaga uno de nuestros procesos (por su archivo de PID) y espera a que suelte el puerto.
apagar() {
    local nombre="$1" puerto="$2" pid
    if pid="$(pid_vivo "$nombre")"; then
        kill -TERM "$pid" 2>/dev/null || true
        if ! esperar_libre "$puerto" 10; then
            aviso "$nombre no soltó el puerto $puerto en 10 s: se fuerza (kill -9)."
            kill -KILL "$pid" $(pids_en_puerto "$puerto") 2>/dev/null || true
            esperar_libre "$puerto" 5 || true
        fi
        ok "$nombre apagado (PID $pid)."
    fi
    rm -f "$PIDS/$nombre.pid"
}

# Arranca gunicorn suelto de la terminal (sigue vivo si se cierra) y guarda su PID.
#   arrancar NOMBRE CARPETA PUERTO APP_WSGI [opciones extra de gunicorn...]
# Las variables de entorno se pasan antes de llamar (con "env" o export en un subshell).
arrancar() {
    local nombre="$1" carpeta="$2" puerto="$3" app="$4"
    shift 4
    mkdir -p "$LOGS" "$PIDS"
    rm -f "$PIDS/$nombre.pid"
    (
        cd "$carpeta"
        setsid nohup "$PY" -m gunicorn --config gunicorn.conf.py --workers 1 \
            --bind "$HOST:$puerto" --pid "$PIDS/$nombre.pid" "$@" "$app" \
            >> "$LOGS/$nombre.log" 2>&1 < /dev/null &
    )
}

# Portero: detrás del túnel (PORTERO_PROXIES=1), un solo proceso. Las IPs marcadas se guardan
# en marcadas.db: sobreviven al paso de :9100 a :8000, a un reinicio y a volver_atras + publicar.
arrancar_portero() {
    printf '%s\n' "$PORTERO_LISTA_BLANCA" > "$DIR_NUEVO/lista_blanca.txt"
    (
        export PORTERO_REAL="http://$HOST:$PUERTO_REAL" PORTERO_COPIA="http://$HOST:$PUERTO_COPIA" \
               PORTERO_PROXIES=1 PORTERO_LISTA_BLANCA="$PORTERO_LISTA_BLANCA" \
               PORTERO_DECISIONES="$DIR_NUEVO/decisiones.jsonl" PORTERO_MEMORIA="$DIR_NUEVO/marcadas.db"
        arrancar "$1" "$APP" "$2" "portero.portero:crear_app()" --config "$APP/portero/gunicorn_portero.py" --threads 16
    )
}
