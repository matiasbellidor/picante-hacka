"""El portero: recibe cada visita, decide adónde va y la reenvía.

    Visitante -> PORTERO :9000 -+- normal   -> tienda REAL  :9001
                                +- atacante -> tienda COPIA :9002 (datos falsos)

Reglas (ver PLAN_PROXY.md):
1. Solo desvía cuando está seguro (ver reglas.py).
2. Ante la duda, a la real.
3. IP marcada queda marcada: todo lo que haga después va a la copia.
4. Si la copia se cae, responde un error genérico. NUNCA manda a la real "por las dudas".
5. Las IPs de la lista blanca (PORTERO_LISTA_BLANCA) nunca se desvían.

Es una app WSGI chica (solo biblioteca estándar) que se corre con gunicorn:
    gunicorn --bind 127.0.0.1:9000 "portero.portero:crear_app()"

Variables de entorno:
    PORTERO_REAL          URL de la tienda real   (por defecto http://127.0.0.1:9001)
    PORTERO_COPIA         URL de la tienda copia  (por defecto http://127.0.0.1:9002)
    PORTERO_LISTA_BLANCA  IPs o redes que nunca se desvían, separadas por coma
    PORTERO_DECISIONES    archivo de decisiones   (por defecto portero/decisiones.jsonl)
    PORTERO_PROXIES       cuántos proxies hay ADELANTE del portero (por defecto 0).
                          Con 0 se usa la IP de la conexión y se ignora X-Forwarded-For.
    PORTERO_TIMEOUT       segundos máximos para que responda la tienda (por defecto 10)
    PORTERO_MODO          sombra (por defecto: anota pero no desvía) o activo. Ver politica.py
    PORTERO_MARCA_MINUTOS minutos que dura la marca de (IP + navegador) (por defecto 30)
"""

import http.client
import json
import os
import sys
import threading
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote, urlsplit

from portero.memoria import Memoria
from portero.politica import Politica
from portero.reglas import COPIA, REAL, decidir, leer_lista_blanca, pares_de_formulario, sin_secretos

CARPETA = os.path.dirname(os.path.abspath(__file__))

LIMITE_CUERPO = 3 * 1024 * 1024   # igual que la tienda (MAX_CONTENT_LENGTH)
MAX_MARCADAS = 100_000            # tope de IPs recordadas (evita llenar la memoria)

# Headers "de salto" (hop-by-hop): son de cada conexión y no se reenvían.
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "trailers", "transfer-encoding", "upgrade", "proxy-connection",
}
# Headers de IP/origen que manda el visitante: se tiran y el portero pone los suyos.
DE_ORIGEN = {"x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "x-real-ip", "forwarded"}

# Caracteres que pueden ir tal cual en ruta + query (el resto se codifica con %).
SEGUROS_EN_URL = "/?#[]@!$&'()*+,;=:-._~%"

# Límites de lo que se anota en decisiones.jsonl.
MAX_RUTA = 300
MAX_VALOR = 500
MAX_CAMPOS = 30
MAX_UA = 200

PAGINA_ERROR = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>{titulo}</title></head>
<body><h1>{titulo}</h1><p>{mensaje}</p></body></html>
"""


def _respuesta_simple(start_response, codigo, titulo, mensaje):
    cuerpo = PAGINA_ERROR.format(titulo=titulo, mensaje=mensaje).encode("utf-8")
    start_response(codigo, [
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(cuerpo))),
        ("Cache-Control", "no-store"),
    ])
    return [cuerpo]


def _texto_wsgi(valor):
    """WSGI entrega los textos como latin-1: se pasan a UTF-8 de verdad."""
    return valor.encode("latin-1").decode("utf-8", errors="replace")


def _recortar(pares):
    return [[k[:100], v[:MAX_VALOR]] for k, v in pares[:MAX_CAMPOS]]


class Portero:
    def __init__(self, url_real, url_copia, lista_blanca="", archivo_decisiones=None, proxies=0, timeout=10.0):
        self.destinos = {REAL: urlsplit(url_real), COPIA: urlsplit(url_copia)}
        self.lista_blanca, invalidas = leer_lista_blanca(lista_blanca)
        for valor in invalidas:
            print(f"AVISO: PORTERO_LISTA_BLANCA tiene un valor que no es IP ni red: {valor!r}", file=sys.stderr)
        self.archivo = archivo_decisiones or os.path.join(CARPETA, "decisiones.jsonl")
        self.proxies = max(0, int(proxies))
        self.timeout = float(timeout)
        self.marcadas = Memoria(os.environ.get("PORTERO_MEMORIA"))  # sobrevive reinicios (memoria.py)
        self.politica = Politica(self.marcadas, self.proxies)       # modo, marcas y puntaje (politica.py)
        self.candado = threading.Lock()

    # --- Quién es -------------------------------------------------------------

    def ip_de(self, environ):
        """IP del visitante. Solo se cree X-Forwarded-For si hay proxies de confianza adelante."""
        ip = environ.get("REMOTE_ADDR", "") or "?"
        if self.proxies > 0:
            cadena = [p.strip() for p in environ.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
            if len(cadena) >= self.proxies:
                ip = cadena[-self.proxies]
        return ip[:45]

    def esquema_de(self, environ):
        if self.proxies > 0:
            cadena = [p.strip() for p in environ.get("HTTP_X_FORWARDED_PROTO", "").split(",") if p.strip()]
            if len(cadena) >= self.proxies and cadena[-self.proxies] in ("http", "https"):
                return cadena[-self.proxies]
        return environ.get("wsgi.url_scheme", "http")

    # --- Leer la petición -----------------------------------------------------

    @staticmethod
    def leer_cuerpo(environ):
        """Devuelve los bytes del cuerpo, o None si pasa el límite de 3 MB."""
        largo = environ.get("CONTENT_LENGTH") or ""
        entrada = environ["wsgi.input"]
        if largo:
            try:
                largo = int(largo)
            except ValueError:
                return b""
            if largo > LIMITE_CUERPO:
                return None
            return entrada.read(largo) if largo > 0 else b""
        if environ.get("wsgi.input_terminated"):
            # Cuerpo "chunked" sin largo: se lee hasta el límite.
            datos = entrada.read(LIMITE_CUERPO + 1)
            return None if len(datos) > LIMITE_CUERPO else datos
        return b""

    @staticmethod
    def headers_de(environ):
        """Headers del visitante como lista (Nombre, valor), sin los de salto ni los de origen."""
        headers = []
        for clave, valor in environ.items():
            if clave.startswith("HTTP_"):
                nombre = clave[5:].replace("_", "-").title()
            elif clave in ("CONTENT_TYPE", "CONTENT_LENGTH"):
                nombre = clave.replace("_", "-").title()
            else:
                continue
            if nombre.lower() in HOP_BY_HOP or nombre.lower() in DE_ORIGEN or nombre.lower() == "content-length":
                continue
            headers.append((nombre, valor))
        return headers

    @staticmethod
    def uri_de(environ):
        """Ruta + query como las mandó el visitante. Lo que no es válido en una URL
        (espacios, acentos) se codifica con %; lo ya codificado queda igual."""
        ruta = (environ.get("RAW_URI") or environ.get("REQUEST_URI") or "").split("?", 1)[0]
        if not ruta.startswith("/"):
            ruta = environ.get("PATH_INFO", "") or "/"
        query = environ.get("QUERY_STRING", "")
        return quote(ruta + ("?" + query if query else ""), safe=SEGUROS_EN_URL, encoding="latin-1")

    # --- Reenviar ---------------------------------------------------------------

    def reenviar(self, destino, metodo, uri, headers, cuerpo):
        """Manda la petición a la tienda elegida. Devuelve (status, razón, headers, cuerpo)."""
        url = self.destinos[destino]
        conexion = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=self.timeout)
        try:
            conexion.request(metodo, uri, body=cuerpo if (cuerpo or metodo in ("POST", "PUT", "PATCH")) else None,
                             headers=dict(headers))
            respuesta = conexion.getresponse()
            datos = respuesta.read()
            # getheaders() conserva los headers repetidos (varios Set-Cookie).
            return respuesta.status, respuesta.reason, respuesta.getheaders(), datos
        finally:
            conexion.close()

    # --- Anotar -----------------------------------------------------------------

    def anotar(self, entrada):
        """Una línea por decisión en decisiones.jsonl. Nunca guarda contraseñas ni cookies."""
        linea = json.dumps(entrada, ensure_ascii=False)
        with self.candado:
            try:
                # 0o600: solo el usuario que corre el portero puede leerlo.
                fd = os.open(self.archivo, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as archivo:
                    archivo.write(linea + "\n")
            except OSError as error:
                print(f"AVISO: no se pudo anotar la decisión en {self.archivo}: {error}", file=sys.stderr)

    # --- La app WSGI --------------------------------------------------------------

    def __call__(self, environ, start_response):
        metodo = environ.get("REQUEST_METHOD", "GET").upper()
        ruta = _texto_wsgi(environ.get("PATH_INFO", "") or "/")
        query = _texto_wsgi(environ.get("QUERY_STRING", ""))
        ip = self.ip_de(environ)

        cuerpo = self.leer_cuerpo(environ)
        if cuerpo is None:
            self.anotar({"hora": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                         "ip": ip, "metodo": metodo, "ruta": ruta[:MAX_RUTA], "destino": "ninguno",
                         "motivo": "cuerpo_muy_grande", "status": 413})
            return _respuesta_simple(start_response, "413 Request Entity Too Large",
                                     "Archivo muy grande", "El máximo es 3 MB.")

        headers = self.headers_de(environ)
        minusculas = {k.lower(): v for k, v in headers}
        tipo = environ.get("CONTENT_TYPE", "")

        ua = minusculas.get("user-agent", "")
        marcadas = {ip} if self.politica.marcado(ip, ua) else set()   # marca = IP + navegador
        decision = decidir(ip, metodo, ruta, query, minusculas, tipo, cuerpo, marcadas, self.lista_blanca)
        destino, extra = self.politica.destino(ip, ua, decision)   # en modo sombra, siempre REAL

        entrada = {
            "hora": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "ip": ip,
            "metodo": metodo,
            "ruta": ruta[:MAX_RUTA],
            "params": _recortar(sin_secretos(parse_qsl(query, keep_blank_values=True))),
            "etiquetas": decision["etiquetas"],
            "seguras": decision["seguras"],
            "destino": destino,
            "motivo": decision["motivo"],
            "ua": ua[:MAX_UA],
            **extra,
        }
        # El formulario se guarda SOLO para la copia (es del atacante), sin campos secretos.
        if destino == COPIA:
            formulario = pares_de_formulario(tipo, cuerpo)
            if formulario:
                entrada["form"] = _recortar(sin_secretos(formulario))

        # Headers hacia la tienda: los del visitante + IP real + esquema.
        headers.append(("X-Forwarded-For", ip))
        headers.append(("X-Forwarded-Proto", self.esquema_de(environ)))

        try:
            status, razon, headers_resp, datos = self.reenviar(destino, metodo, self.uri_de(environ), headers, cuerpo)
        except (OSError, ValueError, http.client.HTTPException) as error:
            # Regla 4: si la tienda elegida no responde, error genérico. Nunca la otra.
            entrada["status"] = 502
            entrada["error"] = type(error).__name__
            self.anotar(entrada)
            return _respuesta_simple(start_response, "502 Bad Gateway",
                                     "Servicio no disponible", "Algo salió mal. Probá de nuevo en unos minutos.")

        entrada["status"] = status
        entrada.update(self.politica.puntuar(ip, ua, metodo, ruta, environ, decision, status))  # solo anota
        self.anotar(entrada)

        salida = [(k, v) for k, v in headers_resp if k.lower() not in HOP_BY_HOP and k.lower() != "content-length"]
        if metodo == "HEAD":
            salida += [(k, v) for k, v in headers_resp if k.lower() == "content-length"]
        else:
            salida.append(("Content-Length", str(len(datos))))
        start_response(f"{status} {razon}", salida)
        return [datos]


def crear_app():
    """Arma el portero con la configuración de las variables de entorno."""
    return Portero(
        url_real=os.environ.get("PORTERO_REAL", "http://127.0.0.1:9001"),
        url_copia=os.environ.get("PORTERO_COPIA", "http://127.0.0.1:9002"),
        lista_blanca=os.environ.get("PORTERO_LISTA_BLANCA", ""),
        archivo_decisiones=os.environ.get("PORTERO_DECISIONES") or None,
        proxies=int(os.environ.get("PORTERO_PROXIES", "0") or 0),
        timeout=float(os.environ.get("PORTERO_TIMEOUT", "10") or 10),
    )
