#!/usr/bin/env bash
# Vuelve a la tienda de antes: gunicorn directo en 127.0.0.1:8000, sin portero (corte de 1-3 s).
#
#   1. Para el portero de :8000 (si está).
#   2. Arranca el gunicorn viejo en :8000 igual que antes (misma carpeta, base, secretos y opciones).
#   3. Comprueba con curl local que responde.
#   4. Pasa a la carpeta vieja las imágenes subidas mientras estuvo la nueva (sin pisar nada).
#   5. Apaga la tienda real nueva, la copia y el portero de ensayo.
#
# No pregunta: está hecho para usarse rápido si algo sale mal. Toma las mismas variables
# que publicar.sh (ver PUBLICAR.md).

set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/online_comun.sh"

[[ -x "$PY" ]] || error "no encuentro python en $PY (pasalo con PY=/ruta/al/python)."

echo "== 1. Parar el portero de :$PUERTO_PUBLICO =="
INICIO="$(ahora_ms)"
if pid_vivo portero-publico >/dev/null; then
    apagar portero-publico "$PUERTO_PUBLICO"
elif escucha "$PUERTO_PUBLICO"; then
    if [[ "$(codigo "http://$HOST:$PUERTO_PUBLICO/")" == 200 ]]; then
        ok "en :$PUERTO_PUBLICO ya atiende otra cosa (no es nuestro portero): no se toca."
        YA_ESTA=1
    else
        error "en :$PUERTO_PUBLICO hay un programa que no es nuestro y no responde. Revisalo a mano: ss -ltnp"
    fi
else
    aviso "no había nada en :$PUERTO_PUBLICO."
fi

if [[ "${YA_ESTA:-0}" == 0 ]]; then
    echo "== 2. Arrancar el gunicorn viejo en :$PUERTO_PUBLICO =="
    mkdir -p "$PIDS"
    (
        cd "$DIR_PROD"
        set -a
        source "$SECRETOS_PROD"
        set +a
        # Mismas variables y opciones que usaba producción antes del portero.
        export DATABASE="$BASE_PROD" REGISTRO_ARCHIVO="$REGISTRO_PROD" COOKIE_SEGURA=1 \
               PAGO_SIMULADO="$PAGO_SIMULADO" PROXIES=1
        setsid nohup "$PY" -m gunicorn --bind "$HOST:$PUERTO_PUBLICO" --workers 1 --threads 8 \
            --pid "$PIDS/viejo.pid" "tienda:create_app()" >> "$DIR_PROD/gunicorn.log" 2>&1 < /dev/null &
    )
    esperar_200 "http://$HOST:$PUERTO_PUBLICO/" 15 \
        || error "el gunicorn viejo no respondió en :$PUERTO_PUBLICO. Mirá $DIR_PROD/gunicorn.log"
    ok "tienda vieja atendiendo en :$PUERTO_PUBLICO. Corte: $(( $(ahora_ms) - INICIO )) ms"
fi

echo "== 3. Comprobación =="
for ruta in / /login; do
    ok ":$PUERTO_PUBLICO$ruta -> $(codigo "http://$HOST:$PUERTO_PUBLICO$ruta")"
done

echo "== 4. Imágenes subidas con la versión nueva =="
if [[ -d "$APP/tienda/static/subidas" && -d "$DIR_PROD/tienda/static/subidas" ]]; then
    cp -an "$APP/tienda/static/subidas/." "$DIR_PROD/tienda/static/subidas/" 2>/dev/null || true
    ok "copiadas a $DIR_PROD/tienda/static/subidas (sin pisar las que ya estaban)"
fi

echo "== 5. Apagar real nueva, copia y portero de ensayo =="
apagar portero "$PUERTO_PORTERO"
apagar real "$PUERTO_REAL"
apagar copia "$PUERTO_COPIA"

echo
echo "LISTO: producción volvió a la tienda de antes en :$PUERTO_PUBLICO (link igual)."
echo "Las decisiones y ataques grabados quedan en $DIR_NUEVO/ para revisarlos."
