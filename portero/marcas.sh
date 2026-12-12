#!/usr/bin/env bash
# IPs marcadas del portero online (las que van a la copia).
#
#   bash portero/marcas.sh lista                  muestra las IPs marcadas
#   bash portero/marcas.sh desmarcar IP [IP...]   saca IPs (ej. un juez desviado por error)
#   bash portero/marcas.sh marcar IP [IP...]      marca a mano (ej. un atacante ya conocido)
#   bash portero/marcas.sh reiniciar              solo reinicia el portero (ej. para aplicar
#                                                 una nueva PORTERO_LISTA_BLANCA)
#
# Si el portero está en :8000, se reinicia para que tome el cambio (corte de menos de 1 s).
# Toma las mismas variables que publicar.sh (ver PUBLICAR.md).

set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/online_comun.sh"

accion="${1:-lista}"
shift || true
MEMORIA="$DIR_NUEVO/marcadas.db"

if [[ "$accion" == lista ]]; then
    [[ -f "$MEMORIA" ]] || { echo "Todavía no hay IPs marcadas ($MEMORIA no existe)."; exit 0; }
    "$PY" - "$MEMORIA" <<'EOF'
import sqlite3, sys
filas = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True).execute(
    "SELECT ip, hora, motivo FROM marcadas ORDER BY orden").fetchall()
for ip, hora, motivo in filas:
    print(f"{ip!r:<42} {hora}  {motivo!r}")
print(f"{len(filas)} IPs marcadas")
EOF
    exit 0
fi

case "$accion" in
    marcar|desmarcar) (( $# )) || error "falta al menos una IP." ;;
    reiniciar) ;;
    *) error "acción desconocida: $accion (lista, marcar, desmarcar, reiniciar)." ;;
esac

ESTABA="$(pid_vivo portero-publico || true)"
INICIO="$(ahora_ms)"
[[ -n "$ESTABA" ]] && apagar portero-publico "$PUERTO_PUBLICO"

if [[ "$accion" != reiniciar ]]; then
    mkdir -p "$DIR_NUEVO"
    "$PY" - "$MEMORIA" "$accion" "$@" <<'EOF'
import ipaddress, os, sqlite3, sys
from datetime import datetime, timezone
archivo, accion, ips = sys.argv[1], sys.argv[2], sys.argv[3:]
os.close(os.open(archivo, os.O_RDWR | os.O_CREAT, 0o600))
con = sqlite3.connect(archivo, timeout=5)
con.execute("CREATE TABLE IF NOT EXISTS marcadas (orden INTEGER PRIMARY KEY AUTOINCREMENT, "
            "ip TEXT NOT NULL UNIQUE, hora TEXT NOT NULL, motivo TEXT NOT NULL DEFAULT '')")
hora = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
for ip in ips:
    try:
        ip = str(ipaddress.ip_address(ip.strip()))
    except ValueError:
        print(f"  [!]  no es una IP, se ignora: {ip!r}")
        continue
    if accion == "marcar":
        cambio = con.execute("INSERT OR IGNORE INTO marcadas (ip, hora, motivo) VALUES (?, ?, 'a mano')", (ip, hora))
    else:
        cambio = con.execute("DELETE FROM marcadas WHERE ip = ?", (ip,))
    print(f"  [OK] {ip}: {accion}" + ("" if cambio.rowcount else " (no hacía falta)"))
con.commit()
con.close()
EOF
fi

if [[ -n "$ESTABA" ]]; then
    arrancar_portero portero-publico "$PUERTO_PUBLICO"
    if ! esperar_200 "http://$HOST:$PUERTO_PUBLICO/" 15; then
        aviso "el portero no volvió en :$PUERTO_PUBLICO. Volviendo a la tienda vieja..."
        bash "$(dirname "${BASH_SOURCE[0]}")/volver_atras.sh"
        exit 1
    fi
    ok "portero reiniciado en :$PUERTO_PUBLICO. Corte: $(( $(ahora_ms) - INICIO )) ms"
    ok "lista blanca: ${PORTERO_LISTA_BLANCA:-(vacía)}"
else
    ok "el portero no estaba en :$PUERTO_PUBLICO: el cambio se usa la próxima vez que arranque."
fi
