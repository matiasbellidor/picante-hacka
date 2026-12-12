#!/usr/bin/env bash
# Pone el PORTERO adelante de la tienda online, sin cambiar el link público.
#
#   Túnel Cloudflare -> 127.0.0.1:8000 = PORTERO -+- normal   -> tienda REAL  :9101 (base de producción)
#                                                 +- atacante -> tienda COPIA :9102 (datos falsos)
#
# Pasos:
#   1. Revisa que todo esté (python, base, secretos, la tienda vieja respondiendo en :8000).
#   2. Respalda la base de producción (copia de seguridad, no la toca).
#   3. Toma el código de la rama main del repo y lo deja en $DIR_NUEVO.
#   4. Levanta la tienda REAL nueva (:9101), la COPIA (:9102) y el portero de ensayo (:9100).
#   5. Comprueba con curl local que los tres responden. Producción sigue igual.
#   6. PREGUNTA. Si respondés "si": para el gunicorn viejo de :8000 y pone el portero ahí
#      (corte de 1-3 segundos). Si algo falla, vuelve solo a la tienda vieja.
#
# Volver atrás: bash portero/volver_atras.sh
# Ensayo sin tocar producción: ver PUBLICAR.md ("Cómo ensayarlo").

set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/online_comun.sh"

echo "== 1. Revisión =="
[[ -x "$PY" ]] || error "no encuentro python en $PY (pasalo con PY=/ruta/al/python)."
"$PY" -c "import flask, gunicorn" 2>/dev/null || error "$PY no tiene flask y gunicorn."
[[ -f "$BASE_PROD" ]] || error "no existe la base $BASE_PROD."
[[ -f "$SECRETOS_PROD" ]] || error "no existen los secretos $SECRETOS_PROD."
command -v ss >/dev/null || error "falta el comando ss."
git -C "$REPO" rev-parse --verify -q "$RAMA^{commit}" >/dev/null || error "no existe la rama $RAMA en $REPO."
VERSION="$(git -C "$REPO" rev-parse --short "$RAMA^{commit}")"
ok "código a publicar: $RAMA ($VERSION)"

[[ "$(codigo "http://$HOST:$PUERTO_PUBLICO/")" == 200 ]] \
    || aviso "la tienda vieja NO responde en :$PUERTO_PUBLICO (se sigue igual)."
if pid="$(pid_vivo portero-publico)" && escucha "$PUERTO_PUBLICO"; then
    error "el portero ya está en :$PUERTO_PUBLICO (PID $pid). Nada que hacer. Para volver: volver_atras.sh"
fi

# Si real, copia y portero de ensayo ya están andando (corrida anterior en la que se dijo "no"),
# no se reinician: se pasa directo a la pregunta.
YA_ANDANDO=1
for nombre in real copia portero; do pid_vivo "$nombre" >/dev/null || YA_ANDANDO=0; done

if [[ $YA_ANDANDO == 0 ]]; then
    for puerto in $PUERTO_PORTERO $PUERTO_REAL $PUERTO_COPIA; do
        escucha "$puerto" && error "el puerto $puerto ya está en uso. No se toca nada (si quedó de una corrida anterior: bash portero/volver_atras.sh)."
    done
    ok "puertos $PUERTO_PORTERO, $PUERTO_REAL y $PUERTO_COPIA libres"

    echo "== 2. Respaldo de la base =="
    mkdir -p "$DIR_NUEVO/respaldos"
    chmod 700 "$DIR_NUEVO" "$DIR_NUEVO/respaldos"
    RESPALDO="$DIR_NUEVO/respaldos/tienda-$(date +%Y%m%d-%H%M%S).db"
    # Copia consistente aunque la tienda esté escribiendo (API de respaldo de SQLite).
    "$PY" - "$BASE_PROD" "$RESPALDO" <<'EOF'
import os, sqlite3, sys
origen = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
os.close(os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT, 0o600))
destino = sqlite3.connect(sys.argv[2])
origen.backup(destino)
destino.close(); origen.close()
EOF
    ok "respaldo: $RESPALDO"

    echo "== 3. Código de $RAMA =="
    for carpeta in "$APP" "$APP_COPIA"; do
        nueva="$carpeta.nueva"
        rm -rf "$nueva"
        mkdir -p "$nueva"
        git -C "$REPO" archive "$RAMA" | tar -x -C "$nueva"
        # Conservar imágenes subidas (de producción y de una corrida anterior). La copia no las lleva.
        if [[ "$carpeta" == "$APP" ]]; then
            for viejas in "$DIR_PROD/tienda/static/subidas" "$carpeta/tienda/static/subidas"; do
                [[ -d "$viejas" ]] && cp -an "$viejas/." "$nueva/tienda/static/subidas/" 2>/dev/null || true
            done
        fi
        rm -rf "$carpeta"
        mv "$nueva" "$carpeta"
    done
    echo "$VERSION" > "$DIR_NUEVO/VERSION"
    ok "código en $APP (real y portero) y $APP_COPIA (copia)"

    echo "== 4. Levantar copia, real y portero de ensayo =="
    "$PY" -c "import sys; sys.path.insert(0, '$APP_COPIA'); from portero.datos_falsos import sembrar; sembrar('$DIR_NUEVO/copia.db')"
    azar() { "$PY" -c "import secrets; print(secrets.token_hex(32))"; }

    # Copia: base propia con datos falsos, claves propias, su propio registro.
    (
        export DATABASE="$DIR_NUEVO/copia.db" SECRET_KEY="$(azar)" PAGO_SECRETO="$(azar)" \
               REGISTRO_ARCHIVO="$DIR_NUEVO/copia.jsonl" COOKIE_SEGURA=1 PROXIES=1 PAGO_SIMULADO="$PAGO_SIMULADO"
        arrancar copia "$APP_COPIA" "$PUERTO_COPIA" "tienda:create_app()"
    )

    # Real: la MISMA base y los MISMOS secretos de producción (las sesiones firmadas siguen valiendo).
    (
        set -a
        source "$SECRETOS_PROD"
        set +a
        export DATABASE="$BASE_PROD" REGISTRO_ARCHIVO="$REGISTRO_PROD" COOKIE_SEGURA=1 PROXIES=1 \
               PAGO_SIMULADO="$PAGO_SIMULADO"
        arrancar real "$APP" "$PUERTO_REAL" "tienda:create_app()"
    )
    esperar_200 "http://$HOST:$PUERTO_COPIA/" 20 || error "la copia no arrancó (ver $LOGS/copia.log)."
    esperar_200 "http://$HOST:$PUERTO_REAL/" 20 || error "la real no arrancó (ver $LOGS/real.log)."

    # Portero de ensayo (todavía no recibe visitas de afuera).
    arrancar_portero portero "$PUERTO_PORTERO"
    esperar_200 "http://$HOST:$PUERTO_PORTERO/" 20 || error "el portero no arrancó (ver $LOGS/portero.log)."
fi

echo "== 5. Comprobación ANTES del cambio (curl local) =="
FALLA=0
for par in "copia:$PUERTO_COPIA:/" "real:$PUERTO_REAL:/" "real:$PUERTO_REAL:/login" \
           "portero:$PUERTO_PORTERO:/" "portero:$PUERTO_PORTERO:/login"; do
    IFS=: read -r nombre puerto ruta <<< "$par"
    c="$(codigo "http://$HOST:$puerto$ruta")"
    if [[ "$c" == 200 ]]; then ok "$nombre :$puerto$ruta -> $c"; else aviso "$nombre :$puerto$ruta -> $c"; FALLA=1; fi
done
[[ $FALLA == 0 ]] || error "algo no responde. Producción NO se tocó. Revisá $LOGS/ y volvé a correr."
c="$(codigo "http://$HOST:$PUERTO_PUBLICO/")"
if [[ "$c" == 200 ]]; then ok "vieja :$PUERTO_PUBLICO/ -> $c"; else aviso "vieja :$PUERTO_PUBLICO/ -> $c (no responde)"; fi

echo
echo "Todo listo. En :$PUERTO_PUBLICO todavía no se cambió nada."
echo "Si seguís: se para el gunicorn viejo y el portero pasa a :$PUERTO_PUBLICO (corte de 1-3 s)."
echo "El link público NO cambia. Las sesiones abiertas se cortan (hay que volver a entrar)."
read -r -p "¿Hacer el cambio ahora? Escribí si para seguir: " respuesta || respuesta=""
if [[ "${respuesta,,}" != "si" && "${respuesta,,}" != "sí" ]]; then
    echo "No se cambió nada en :$PUERTO_PUBLICO. Real, copia y portero de ensayo siguen andando."
    echo "Para hacer el cambio más tarde: volvé a correr este script (no los reinicia)."
    echo "Para apagarlos sin cambiar nada: bash portero/volver_atras.sh"
    exit 0
fi

echo "== 6. Cambio =="
VIEJOS=( $(pids_en_puerto "$PUERTO_PUBLICO") )
if (( ${#VIEJOS[@]} )); then
    MASTER="$(master_de "${VIEJOS[@]}")"
    # Se anota qué había, para volver atrás igual.
    {
        echo "fecha: $(date -Iseconds)"
        echo "pids: ${VIEJOS[*]} (master $MASTER)"
        echo "comando: $(tr '\0' ' ' < "/proc/$MASTER/cmdline" 2>/dev/null)"
        echo "carpeta: $(readlink "/proc/$MASTER/cwd" 2>/dev/null)"
    } > "$DIR_NUEVO/viejo.txt"
    INICIO="$(ahora_ms)"
    kill -TERM "$MASTER"
    if ! esperar_libre "$PUERTO_PUBLICO" 15; then
        aviso "el viejo no soltó :$PUERTO_PUBLICO en 15 s: se fuerza."
        kill -KILL "${VIEJOS[@]}" 2>/dev/null || true
        esperar_libre "$PUERTO_PUBLICO" 5 || error "el puerto $PUERTO_PUBLICO sigue ocupado. Correr volver_atras.sh."
    fi
    ok "gunicorn viejo parado (PID $MASTER)"
else
    aviso "no había nada en :$PUERTO_PUBLICO."
    INICIO="$(ahora_ms)"
fi

arrancar_portero portero-publico "$PUERTO_PUBLICO"

if ! esperar_200 "http://$HOST:$PUERTO_PUBLICO/" 15; then
    aviso "el portero no respondió en :$PUERTO_PUBLICO. Volviendo a la tienda vieja..."
    bash "$(dirname "${BASH_SOURCE[0]}")/volver_atras.sh"
    exit 1
fi
FIN="$(ahora_ms)"
ok "portero atendiendo en :$PUERTO_PUBLICO. Corte: $(( FIN - INICIO )) ms"

echo "== 7. Comprobación DESPUÉS del cambio =="
for ruta in / /login /productos/1; do
    ok ":$PUERTO_PUBLICO$ruta -> $(codigo "http://$HOST:$PUERTO_PUBLICO$ruta")"
done
PID_PUB="$(pid_vivo portero-publico || true)"
if [[ -n "$PID_PUB" ]] && pids_en_puerto "$PUERTO_PUBLICO" | grep -qx "$PID_PUB"; then
    ok "en :$PUERTO_PUBLICO escucha el portero (PID $PID_PUB)"
else
    aviso "no pude confirmar que el PID de :$PUERTO_PUBLICO sea el portero."
fi
# El de ensayo ya no hace falta (tendría su propia lista de IPs marcadas).
apagar portero "$PUERTO_PORTERO"

echo
echo "LISTO. Link público igual, ahora con el portero adelante."
echo "  decisiones del portero: $DIR_NUEVO/decisiones.jsonl"
echo "  ataques en la copia:    $DIR_NUEVO/copia.jsonl"
echo "  IPs marcadas:           $DIR_NUEVO/marcadas.db"
echo "  panel en vivo:          cd $APP && PORTERO_DECISIONES=$DIR_NUEVO/decisiones.jsonl PORTERO_MEMORIA=$DIR_NUEVO/marcadas.db $PY -m portero.estado --seguir"
echo "  logs:                   $LOGS/"
echo "  volver atrás:           bash $(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/volver_atras.sh"
