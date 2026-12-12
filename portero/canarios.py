"""Canarios y cebos de la tienda copia: marcas únicas escondidas en los datos inventados.

Cada cliente inventado de la copia (portero/datos_falsos.py) lleva un código único:
- en el email:      lucia.ferreyra+csvfpg@example.com   (etiqueta "+csvfpg")
- en la dirección:  "..., C1406MTD CABA"                 (las 3 letras del código postal)
- en su reseña:     el texto de cada reseña inventada es único.
Además la copia sirve CEBOS: un /.env falso con claves, token y un cupón inventados
(datos_falsos.CEBOS), y un robots.txt que "esconde" rutas trampa.
Todo eso SOLO existe en la copia. Si aparece en otro lado (un pedido a la tienda real,
un log, un pegado en internet), alguien se llevó datos de la trampa.

Usos:

1) Buscar canarios en un archivo de texto o log:
       python -m portero.canarios buscar <archivo> [--todos]
   Sale con código 0 si no hay ninguno, 3 si encontró alguno (sirve para alarmas)
   y 2 si hubo un error. --todos también busca los nombres (pueden dar falsos positivos:
   hay personas reales que se llaman igual). `python -m portero.canarios listar`
   muestra todos.
       python -m portero.canarios buscar portero/copia.jsonl      # el atacante USÓ un canario
       python -m portero.canarios buscar instance/registro.jsonl  # alguien probó un dato
                                                                  # robado en la tienda REAL

2) es_canario(texto): función pura para el portero. True si el texto trae un canario
   SEGURO (email, etiqueta, dirección completa o cebo): eso es casi seguro un atacante
   que robó la trampa (canario cruzado). No mira nombres, códigos postales sueltos ni
   reseñas, que podría escribir un cliente real por casualidad.

3) Envoltorios WSGI (se usan desde portero/levantar.sh):
   - "portero.canarios:crear_copia()": la copia. Sirve el /.env falso y robots.txt, y
     anota "canario_leido" cuando una página MUESTRA un canario.
   - "portero.canarios:crear_real()": la real. Sirve el mismo robots.txt y anota
     "canario_robado" cuando un pedido TRAE un canario (ej. login con un email canario
     o con la clave del .env falso, el cupón del .env en el carrito).
   Las líneas van a portero/canarios.jsonl (o CANARIOS_ARCHIVO): hora, IP, ruta,
   etiqueta y qué canarios (id y tipo; nunca el resto del pedido). No cambian la respuesta.
"""

import html
import io
import json
import os
import sys
import threading
from datetime import datetime, timezone
from urllib.parse import unquote, unquote_plus

from portero.datos_falsos import CEBOS, todas_las_resenas, usuarios_falsos

CARPETA = os.path.dirname(os.path.abspath(__file__))
MAX_RESPUESTA = 512 * 1024    # respuestas más grandes no se revisan
MAX_PETICION = 64 * 1024      # cuerpos más grandes no se revisan (no se leen)
MAX_ARCHIVO = 50 * 1024 * 1024
TIPOS_TEXTO = ("text/", "json", "xml", "javascript")

# Los que busca `buscar` por defecto. "nombre" solo con --todos (hay gente real con esos nombres).
FUERTES = {"email", "etiqueta", "direccion", "cpa", "resena", "cebo"}
# Los que bastan para marcar a alguien como atacante (sin falsos positivos posibles).
SEGUROS = {"email", "etiqueta", "direccion", "cebo"}


def lista():
    """Todos los canarios: dicts con id, tipo, valor y de quién es."""
    canarios = []
    for u in usuarios_falsos():
        c = u["canario"]
        canarios.append({"id": c, "tipo": "email", "valor": u["email"], "de": u["nombre"]})
        canarios.append({"id": c, "tipo": "etiqueta", "valor": f"+{c}@", "de": u["nombre"]})
        canarios.append({"id": c, "tipo": "nombre", "valor": u["nombre"], "de": u["nombre"]})
        if u["direccion"]:
            canarios.append({"id": c, "tipo": "direccion", "valor": u["direccion"], "de": u["nombre"]})
            canarios.append({"id": c, "tipo": "cpa", "valor": u["cpa"], "de": u["nombre"]})
    for n, texto in enumerate(todas_las_resenas(), 1):
        canarios.append({"id": f"r{n:02d}", "tipo": "resena", "valor": texto, "de": "reseña inventada"})
    for nombre, valor in CEBOS.items():
        canarios.append({"id": f"env-{nombre.lower()}", "tipo": "cebo", "valor": valor, "de": ".env falso"})
    return canarios


CANARIOS = lista()


# --- Cebos que sirve la copia -------------------------------------------------------

# El mismo robots.txt en real y copia: "esconde" rutas que no existen. Quien las pide
# cae en las rutas trampa del portero (/admin-viejo, /backup...) y queda marcado.
ROBOTS = """User-agent: *
Disallow: /admin/
Disallow: /admin-viejo/
Disallow: /backup/
Disallow: /carrito/
Disallow: /pedidos/
Disallow: /perfil/
"""

ENV_FALSO = f"""# Producción - no subir al repo
FLASK_ENV=production
SECRET_KEY={CEBOS["SECRET_KEY"]}
DATABASE_URL=postgresql://picante_app:{CEBOS["DB_CLAVE"]}@10.20.0.15:5432/picante
PAGO_SECRETO={CEBOS["PAGO_SECRETO"]}
PAGO_SIMULADO=0
ADMIN_EMAIL={usuarios_falsos()[-1]["email"]}
ADMIN_CLAVE={CEBOS["ADMIN_CLAVE"]}
CUPON_EMPLEADOS={CEBOS["CUPON_EMPLEADOS"]}
ENVIOS_API_URL=https://api.envios.example.com/v2
ENVIOS_TOKEN={CEBOS["ENVIOS_TOKEN"]}
SMTP_HOST=smtp.example.com
SMTP_USUARIO=avisos@example.com
SMTP_CLAVE={CEBOS["SMTP_CLAVE"]}
"""


# --- Buscar --------------------------------------------------------------------------

def _variantes(texto):
    """El texto en minúsculas: tal cual, sin escapes de HTML y sin %xx de URL (con y sin
    '+' como espacio: en un email el '+' es parte del canario; en un formulario, un espacio)."""
    if isinstance(texto, bytes):
        texto = texto.decode("utf-8", errors="replace")
    texto = texto.lower()
    sin_html = html.unescape(texto)
    return {texto, sin_html, unquote(texto), unquote(sin_html), unquote_plus(texto), unquote_plus(sin_html)}


def buscar_en_texto(texto, tipos=FUERTES):
    """Devuelve los canarios que aparecen en el texto (str o bytes)."""
    variantes = _variantes(texto)
    return [c for c in CANARIOS if c["tipo"] in tipos and any(c["valor"].lower() in v for v in variantes)]


def es_canario(texto):
    """True si el texto trae un canario seguro (email, etiqueta, dirección o cebo).
    Función pura, sin efectos: la puede llamar el portero con la ruta, la query, el cuerpo
    o los headers de un pedido. Si da True, es casi seguro alguien que robó la trampa."""
    if not texto:
        return False
    return bool(buscar_en_texto(texto, SEGUROS))


def buscar_en_archivo(ruta, tipos=FUERTES):
    """Revisa un archivo línea por línea. Devuelve [(número de línea, canario), ...]."""
    hallados = []
    with open(ruta, encoding="utf-8", errors="replace") as archivo:
        for numero, linea in enumerate(archivo, 1):
            for canario in buscar_en_texto(linea, tipos):
                hallados.append((numero, canario))
    return hallados


# --- Envoltorios para la copia y la real ---------------------------------------------

def _cuerpo_de(environ):
    """Lee el cuerpo (si es chico) y lo deja de nuevo disponible para la app."""
    try:
        largo = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return b""
    if largo <= 0 or largo > MAX_PETICION:
        return b""
    datos = environ["wsgi.input"].read(largo)
    environ["wsgi.input"] = io.BytesIO(datos)
    environ["CONTENT_LENGTH"] = str(len(datos))
    return datos


def texto_del_pedido(environ, cuerpo=b""):
    """Todo lo que manda el visitante y puede traer un canario: ruta, query, headers y cuerpo."""
    partes = [environ.get("PATH_INFO", ""), environ.get("QUERY_STRING", "")]
    partes += [str(v) for k, v in environ.items() if k.startswith("HTTP_") and k != "HTTP_X_FORWARDED_FOR"]
    partes.append(cuerpo.decode("utf-8", errors="replace"))
    return "\n".join(partes)


class VigiaCanarios:
    """Envoltorio WSGI. modo="copia": sirve el .env falso y anota los canarios que se
    MUESTRAN. modo="real": anota los canarios que LLEGAN en un pedido (canario robado)."""

    def __init__(self, app, archivo=None, modo="copia"):
        if modo not in ("copia", "real"):
            raise ValueError("modo tiene que ser 'copia' o 'real'")
        self.app = app
        self.modo = modo
        self.archivo = archivo or os.environ.get("CANARIOS_ARCHIVO") or os.path.join(CARPETA, "canarios.jsonl")
        self.candado = threading.Lock()

    @staticmethod
    def ip_de(environ):
        # Detrás del portero, la IP del visitante es la última de X-Forwarded-For.
        cadena = [p.strip() for p in environ.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        return (cadena[-1] if cadena else environ.get("REMOTE_ADDR", "?"))[:45]

    def anotar(self, environ, etiqueta, status, canarios):
        entrada = {
            "hora": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "ip": self.ip_de(environ),
            "metodo": environ.get("REQUEST_METHOD", "?"),
            "ruta": environ.get("PATH_INFO", "")[:300],
            "status": status,
            "etiqueta": etiqueta,
            "canarios": [{"id": c["id"], "tipo": c["tipo"], "de": c["de"]} for c in canarios],
        }
        with self.candado:
            try:
                if os.path.exists(self.archivo) and os.path.getsize(self.archivo) > MAX_ARCHIVO:
                    os.replace(self.archivo, self.archivo + ".1")
                fd = os.open(self.archivo, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as archivo:
                    archivo.write(json.dumps(entrada, ensure_ascii=False) + "\n")
            except OSError as error:
                print(f"AVISO: no se pudo anotar el canario en {self.archivo}: {error}", file=sys.stderr)
        if etiqueta == "canario_robado":
            print(f"ALERTA canario_robado: {entrada['ip']} {entrada['metodo']} {entrada['ruta']} "
                  f"{[c['id'] for c in canarios]}", file=sys.stderr)

    def __call__(self, environ, start_response):
        if self.modo == "real":
            try:
                canarios = buscar_en_texto(texto_del_pedido(environ, _cuerpo_de(environ)), SEGUROS)
                if canarios:
                    self.anotar(environ, "canario_robado", None, canarios)
            except Exception as error:  # el vigía nunca rompe la tienda
                print(f"AVISO: falló la revisión de canarios: {error!r}", file=sys.stderr)
            return self.app(environ, start_response)

        if environ.get("PATH_INFO") == "/.env" and environ.get("REQUEST_METHOD") in ("GET", "HEAD"):
            return self._env_falso(environ, start_response)

        respuesta = {}

        def anotar_inicio(status, headers, exc_info=None):
            respuesta["status"] = status
            respuesta["tipo"] = next((v for k, v in headers if k.lower() == "content-type"), "")
            return start_response(status, headers, exc_info) if exc_info else start_response(status, headers)

        return self._revisar(environ, respuesta, self.app(environ, anotar_inicio))

    def _env_falso(self, environ, start_response):
        """Sirve el .env falso. Pasa igual por la tienda (así el registro de la copia lo anota
        y la respuesta lleva los mismos headers que cualquier otra página); solo cambia el cuerpo."""
        capturado = {}

        def guardar(status, headers, exc_info=None):
            capturado["headers"] = headers
            return lambda _datos: None

        resultado = self.app(environ, guardar)
        try:
            for _ in resultado:
                pass
        finally:
            if hasattr(resultado, "close"):
                resultado.close()
        cuerpo = ENV_FALSO.encode("utf-8")
        headers = [(k, v) for k, v in capturado.get("headers", [])
                   if k.lower() not in ("content-type", "content-length")]
        headers += [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(cuerpo)))]
        start_response("200 OK", headers)
        self.anotar(environ, "cebo_servido", 200, [c for c in CANARIOS if c["tipo"] == "cebo"])
        return [b""] if environ.get("REQUEST_METHOD") == "HEAD" else [cuerpo]

    def _revisar(self, environ, respuesta, resultado):
        partes, largo = [], 0
        try:
            for parte in resultado:
                largo += len(parte)
                if largo <= MAX_RESPUESTA:
                    partes.append(parte)
                yield parte
        finally:
            if hasattr(resultado, "close"):
                resultado.close()
        try:
            if partes and largo <= MAX_RESPUESTA and any(t in respuesta.get("tipo", "") for t in TIPOS_TEXTO):
                canarios = buscar_en_texto(b"".join(partes), FUERTES | {"nombre"})
                if canarios:
                    status = respuesta.get("status", "")
                    self.anotar(environ, "canario_leido", int(status[:3]) if status[:3].isdigit() else status,
                                canarios)
        except Exception as error:  # anotar nunca rompe la respuesta
            print(f"AVISO: falló la revisión de canarios: {error!r}", file=sys.stderr)


def _con_robots(app):
    """Agrega /robots.txt a la tienda (la misma respuesta en real y copia)."""
    from flask import Response

    app.add_url_rule("/robots.txt", "robots", lambda: Response(ROBOTS, mimetype="text/plain"))
    return app


def crear_copia():
    """La tienda copia con cebos y vigía de canarios (para gunicorn)."""
    from tienda import create_app

    return VigiaCanarios(_con_robots(create_app()), modo="copia")


def crear_real():
    """La tienda real con el mismo robots.txt y el vigía de canarios robados (para gunicorn)."""
    from tienda import create_app

    return VigiaCanarios(_con_robots(create_app()), modo="real")


# --- Línea de comandos -----------------------------------------------------------

USO = """Uso:
  python -m portero.canarios buscar <archivo> [--todos]   busca canarios en un texto/log
  python -m portero.canarios listar                       muestra todos los canarios"""


def main(argumentos):
    if argumentos == ["listar"]:
        for c in CANARIOS:
            print(f"{c['id']:<16} {c['tipo']:<10} {c['valor']}   ({c['de']})")
        return 0
    if argumentos[:1] == ["buscar"] and len(argumentos) in (2, 3):
        if len(argumentos) == 3 and argumentos[2] != "--todos":
            print(USO, file=sys.stderr)
            return 2
        ruta = argumentos[1]
        tipos = FUERTES | {"nombre"} if len(argumentos) == 3 else FUERTES
        try:
            hallados = buscar_en_archivo(ruta, tipos)
        except OSError as error:
            print(f"No se pudo leer {ruta}: {error}", file=sys.stderr)
            return 2
        if not hallados:
            print(f"Sin canarios en {ruta}.")
            return 0
        print(f"ALERTA: {len(hallados)} canario(s) en {ruta}. Estos datos solo existen en la tienda copia:")
        for numero, c in hallados:
            print(f"  línea {numero}: [{c['id']}] {c['tipo']}: {c['valor']}  ({c['de']})")
        return 3
    print(USO, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
