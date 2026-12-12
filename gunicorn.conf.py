"""Configuración de gunicorn para producción.

Uso: gunicorn --config gunicorn.conf.py "tienda:create_app()"
"""

import os

# Escuchar en todas las interfaces, en el puerto que da la plataforma ($PORT).
bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# UN solo proceso con varios threads, a propósito:
# - El límite de intentos de login (y otros contadores) se guarda en la memoria del proceso.
#   Con 2 o más workers cada uno tendría su propio contador y un atacante tendría
#   N veces más intentos (el balanceo entre workers los reparte).
# - SQLite permite un solo escritor a la vez; con un proceso hay menos bloqueos
#   ("database is locked") que con varios procesos peleando por el archivo.
# Los threads alcanzan para atender varios pedidos a la vez en una tienda chica.
workers = int(os.environ.get("WEB_WORKERS", "1"))
worker_class = "gthread"
threads = int(os.environ.get("WEB_THREADS", "8"))

# Cortar pedidos que tarden demasiado (evita que un pedido lento bloquee al worker).
timeout = 30
graceful_timeout = 20
keepalive = 5

# NO usar max_requests: reiniciaría el worker y borraría los contadores de intentos de login.

# Límites del pedido HTTP (valores por defecto de gunicorn, explícitos para que se vean).
limit_request_line = 4094
limit_request_fields = 100
limit_request_field_size = 8190

# En Docker conviene que el "latido" del worker vaya a memoria y no al disco.
if os.path.isdir("/dev/shm"):
    worker_tmp_dir = "/dev/shm"

# Gunicorn 23+ abre un "socket de control" en ~/.gunicorn; no lo usamos y el usuario
# "tienda" no tiene carpeta personal, así que lo apagamos (versiones viejas ignoran esta línea).
control_socket_disable = True

# Headers X-Forwarded-*: gunicorn solo les cree a estas IPs (por defecto, localhost).
# NO poner "*": cualquiera podría falsear su IP o el esquema https.
# La IP real del cliente detrás del proxy de la plataforma se resuelve en la app con
# ProxyFix (variable PROXIES, ver README.md), no acá.
forwarded_allow_ips = "127.0.0.1,::1"

# Logs a la salida estándar (la plataforma los muestra en su panel).
accesslog = "-"
errorlog = "-"
loglevel = "info"

# Header "Server": gunicorn no tiene opción para cambiarlo, pero lo lee de la variable
# gunicorn.http.wsgi.SERVER al armar cada respuesta. Se reemplaza acá para no anunciar
# el nombre del servidor (la app Flask no puede tocarlo: lo agrega gunicorn después).
import gunicorn.http.wsgi  # noqa: E402

gunicorn.http.wsgi.SERVER = "tienda"
