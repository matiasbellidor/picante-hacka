# Imagen de producción de la tienda.
# Construir:  docker build -t tienda .
# Correr:     docker run -p 8000:8000 -e SECRET_KEY=... -e PAGO_SECRETO=... -v tienda-datos:/data tienda
FROM python:3.12-slim

# Python sin archivos .pyc y con logs al instante.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # La base SQLite va al volumen /data (la app lee DATABASE).
    DATABASE=/data/tienda.db \
    # Nunca modo debug en producción.
    FLASK_DEBUG=0 \
    # Producción va por HTTPS: cookie solo por HTTPS y header HSTS.
    COOKIE_SEGURA=1 \
    PORT=8000

# Variables que se ponen en la plataforma (no acá):
# - SECRET_KEY y PAGO_SECRETO: secretos, obligatorios.
# - PROXIES=1 si la plataforma pone un proxy adelante (casi siempre): IP real del cliente.
# - PAGO_SIMULADO: apagada por defecto. Hasta tener la pasarela real hay que poner
#   PAGO_SIMULADO=1 a mano, sabiendo que con ella cualquiera puede "pagar" gratis (sandbox).

WORKDIR /app

# Usuario sin privilegios: si alguien rompe la app, no es root dentro del contenedor.
RUN groupadd --system --gid 10001 tienda \
    && useradd --system --uid 10001 --gid tienda --no-create-home --shell /usr/sbin/nologin tienda

# Primero las dependencias (aprovecha la caché de Docker).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Código: queda de root y solo lectura para el usuario "tienda".
COPY tienda/ ./tienda/
COPY gunicorn.conf.py .

# Datos que cambian (base y subidas) viven en /data, el único lugar con escritura.
# Las subidas de la app van a tienda/static/subidas: lo convertimos en un enlace a /data/subidas
# para que también queden en el volumen.
RUN mkdir -p /data/subidas /app/instance \
    && rm -rf /app/tienda/static/subidas \
    && ln -s /data/subidas /app/tienda/static/subidas \
    && chown -R tienda:tienda /data /app/instance

USER tienda

VOLUME ["/data"]
EXPOSE 8000

# Arranque:
# - Normal: corre como "tienda" (sin root), crea /data/subidas y lanza gunicorn.
# - Si la plataforma arranca el contenedor como root (ej. Railway con RAILWAY_RUN_UID=0,
#   porque monta los volúmenes como root), primero le da /data al usuario "tienda" y
#   después baja a ese usuario con setpriv. Gunicorn NUNCA corre como root.
# La configuración (puerto, workers, threads) está en gunicorn.conf.py.
CMD ["sh", "-c", "mkdir -p /data/subidas && if [ \"$(id -u)\" = 0 ]; then chown -R tienda:tienda /data && exec setpriv --reuid=tienda --regid=tienda --init-groups gunicorn --config gunicorn.conf.py 'tienda:create_app()'; else exec gunicorn --config gunicorn.conf.py 'tienda:create_app()'; fi"]
