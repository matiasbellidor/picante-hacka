"""Configuración de gunicorn SOLO para el portero (la usa levantar.sh).

    gunicorn --config portero/gunicorn_portero.py --bind 127.0.0.1:9000 "portero.portero:crear_app()"

Por qué no el gunicorn.conf.py de la raíz:
- Ese le cree a los headers X-Forwarded-* y SCRIPT_NAME que vienen de 127.0.0.1. Detrás de un
  túnel TODAS las visitas llegan desde 127.0.0.1, así que cualquier visitante podría elegir el
  esquema (https) o cambiar SCRIPT_NAME. El portero resuelve la IP real él mismo
  (PORTERO_PROXIES): gunicorn no le cree a nadie.
- Sin un tope de espera, unas decenas de conexiones que mandan los headers a medias
  ("slowloris") toman todos los hilos y nadie más entra. Acá cada lectura del socket tiene
  un máximo de PORTERO_LECTURA segundos (por defecto 10): si el visitante se queda callado,
  se corta su conexión y el hilo queda libre.
"""

import os

forwarded_allow_ips = ""        # no se le cree a ningún "proxy" de adelante
secure_scheme_headers = {}      # el esquema no se toma de headers del visitante
forwarder_headers = ""          # SCRIPT_NAME / PATH_INFO no se toman de headers

worker_class = "gthread"
keepalive = 5

# Gunicorn 23+ abre un "socket de control" en ~/.gunicorn; el portero no lo usa.
control_socket_disable = True

LECTURA = float(os.environ.get("PORTERO_LECTURA", "10") or 10)


def post_worker_init(worker):
    """Pone un tope de espera a cada lectura del socket de cada visitante.

    gthread deja el socket "bloqueante sin tope" antes de leer los headers; acá se envuelve
    esa preparación para agregarle el tope. Si otra versión de gunicorn cambia por dentro,
    solo se avisa (el portero sigue andando, sin esta protección)."""
    try:
        from gunicorn.workers import gthread

        original = gthread.TConn.init
    except (ImportError, AttributeError):
        worker.log.warning("portero: no se pudo poner el tope de lectura (slowloris) en esta versión de gunicorn")
        return
    if getattr(original, "_portero", False):
        return

    def init_con_tope(conexion):
        original(conexion)
        conexion.sock.settimeout(LECTURA)

    init_con_tope._portero = True
    gthread.TConn.init = init_con_tope
