"""Reglas de detección del Vigía (copia dentro de la tienda).

Copia de vigia/reglas.py: la carpeta vigia/ no se instala con la tienda.
Si se cambia una regla, cambiarla en los dos lados. Única diferencia:
el catálogo tiene además los tipos "trampa" (rutas trampa) y "error_servidor"
(respuestas 500), que pone registro.py.

Cada regla mira la petición (o la respuesta) y, si encuentra algo,
devuelve un "hallazgo" con: tipo de ataque, gravedad, puntos,
explicación simple y cómo arreglarlo en el código.
"""

import base64
import json
import re
import time
from collections import defaultdict, deque
from urllib.parse import unquote_plus

# ---------------------------------------------------------------------------
# Catálogo: qué es cada ataque y cómo se arregla
# ---------------------------------------------------------------------------
CATALOGO = {
    "sqli": {
        "nombre": "Inyección SQL",
        "gravedad": "CRÍTICA",
        "explicacion": "Intenta meter órdenes en la base de datos para saltarse el login o robar datos.",
        "arreglo": "Usar consultas parametrizadas (placeholders ? o $1). Nunca armar el SQL pegando texto del usuario.",
    },
    "xss": {
        "nombre": "XSS (código JavaScript inyectado)",
        "gravedad": "ALTA",
        "explicacion": "Intenta meter código JavaScript que se ejecute en el navegador de otros usuarios.",
        "arreglo": "Escapar todo lo que se muestra en HTML (usar el motor de plantillas, no innerHTML). Agregar header Content-Security-Policy.",
    },
    "traversal": {
        "nombre": "Lectura de archivos (path traversal)",
        "gravedad": "ALTA",
        "explicacion": "Usa ../ para salir de la carpeta permitida y leer archivos del servidor.",
        "arreglo": "No usar nombres de archivo que vengan del usuario. Si hace falta, normalizar la ruta y verificar que quede dentro de la carpeta permitida.",
    },
    "cmdi": {
        "nombre": "Inyección de comandos",
        "gravedad": "CRÍTICA",
        "explicacion": "Intenta ejecutar comandos del sistema operativo en el servidor.",
        "arreglo": "No pasar texto del usuario a una shell. Usar funciones sin shell y listas blancas de valores permitidos.",
    },
    "ssrf": {
        "nombre": "SSRF (el servidor pide URLs internas)",
        "gravedad": "ALTA",
        "explicacion": "Intenta que el servidor visite direcciones internas (localhost, metadata de la nube).",
        "arreglo": "Si la app descarga URLs, permitir solo dominios de una lista blanca y bloquear IPs internas.",
    },
    "ruta_sensible": {
        "nombre": "Búsqueda de archivos sensibles",
        "gravedad": "MEDIA",
        "explicacion": "Busca archivos que no deberían ser públicos (.env, .git, backups, paneles de admin).",
        "arreglo": "No servir archivos de configuración ni backups. Proteger /admin con login y rol de administrador.",
    },
    "scanner": {
        "nombre": "Herramienta de ataque automática",
        "gravedad": "MEDIA",
        "explicacion": "La petición viene de un programa de hacking conocido (sqlmap, nikto, etc.).",
        "arreglo": "No es una falla en sí: indica que alguien está escaneando. Revisar qué rutas probó.",
    },
    "precio": {
        "nombre": "Manipulación de precio o cantidad",
        "gravedad": "CRÍTICA",
        "explicacion": "Manda precio, descuento o cantidad negativa desde el navegador para pagar menos.",
        "arreglo": "El precio SIEMPRE se calcula en el servidor desde la base de datos. Validar cantidad > 0 y con un máximo.",
    },
    "mass_assignment": {
        "nombre": "Asignación masiva (volverse admin)",
        "gravedad": "CRÍTICA",
        "explicacion": "Manda campos como role/isAdmin para darse permisos que no le corresponden.",
        "arreglo": "Aceptar solo los campos permitidos (lista blanca). Nunca copiar el JSON entero al usuario de la base.",
    },
    "jwt_none": {
        "nombre": "Token JWT falsificado (alg: none)",
        "gravedad": "CRÍTICA",
        "explicacion": "Manda un token sin firma para hacerse pasar por otro usuario.",
        "arreglo": "Verificar la firma del JWT y fijar el algoritmo permitido (por ejemplo solo HS256).",
    },
    "idor": {
        "nombre": "IDOR: mirar datos de otros usuarios",
        "gravedad": "CRÍTICA",
        "explicacion": "Va cambiando el número de la URL (/pedidos/1, /2, /3...) para ver datos ajenos.",
        "arreglo": "En cada consulta verificar que el objeto pertenezca al usuario logueado (WHERE id=? AND user_id=?).",
    },
    "fuerza_bruta": {
        "nombre": "Fuerza bruta en el login",
        "gravedad": "ALTA",
        "explicacion": "Prueba muchas contraseñas seguidas.",
        "arreglo": "Limitar intentos por IP/usuario (rate limit), bloqueo temporal y contraseñas hasheadas con bcrypt/argon2.",
    },
    "flood": {
        "nombre": "Demasiadas peticiones",
        "gravedad": "MEDIA",
        "explicacion": "Manda muchas peticiones por segundo (escaneo o intento de tirar el sitio).",
        "arreglo": "Agregar rate limit por IP.",
    },
    "trampa": {
        "nombre": "Cayó en una ruta trampa",
        "gravedad": "ALTA",
        "explicacion": "Pidió una ruta que ningún usuario normal pide (/.env, /.git/config, /backup.sql...). Casi seguro es un atacante.",
        "arreglo": "No es una falla: la ruta no existe y responde 404. Sirve para identificar la IP y revisar todo lo que hizo.",
    },
    "error_servidor": {
        "nombre": "La tienda respondió un error 500",
        "gravedad": "MEDIA",
        "explicacion": "Algo explotó adentro. El usuario ve un mensaje genérico, pero si un atacante lo provoca a propósito, encontró una entrada que el código no esperaba.",
        "arreglo": "Mirar la petición (ruta, query y cuerpo) en el registro, reproducirla en una prueba y validar esa entrada.",
    },
    # --- Hallazgos en la RESPUESTA (lo que sale de la tienda) ---
    "fuga_error_sql": {
        "nombre": "La tienda muestra errores de base de datos",
        "gravedad": "ALTA",
        "explicacion": "La respuesta tiene un error SQL: es señal de que la inyección SQL probablemente FUNCIONA.",
        "arreglo": "Arreglar la consulta (parametrizada) y no mostrar errores internos al usuario.",
    },
    "fuga_stacktrace": {
        "nombre": "La tienda muestra errores internos",
        "gravedad": "MEDIA",
        "explicacion": "La respuesta muestra un error con detalles del código (stack trace).",
        "arreglo": "Desactivar el modo debug y devolver un mensaje de error genérico.",
    },
    "fuga_secreto": {
        "nombre": "La tienda filtra datos secretos",
        "gravedad": "CRÍTICA",
        "explicacion": "La respuesta contiene contraseñas, hashes o claves.",
        "arreglo": "No devolver nunca campos como password/hash/claves. Elegir a mano qué campos se mandan.",
    },
    "xss_reflejado": {
        "nombre": "XSS CONFIRMADO (la tienda devolvió el código)",
        "gravedad": "CRÍTICA",
        "explicacion": "El código JavaScript que mandó el atacante volvió tal cual en la página: el ataque funciona.",
        "arreglo": "Escapar la salida HTML en ese lugar exacto.",
    },
}


def _h(tipo, puntos, evidencia):
    """Arma un hallazgo con los datos del catálogo."""
    info = CATALOGO[tipo]
    return {"tipo": tipo, "puntos": puntos, "evidencia": evidencia[:200], **info}


# ---------------------------------------------------------------------------
# Reglas sobre el texto de la petición (URL + body)
# ---------------------------------------------------------------------------
PATRONES = [
    # Ojo con los falsos positivos en reseñas y direcciones ("Lote 'B' #3", "'premium' -- vale",
    # "Best 'mate' and 100%", "; update del pedido"). Por eso:
    # - ' or/and solo cuenta si sigue una comparación (= < >) o un número y fin de valor;
    #   entre la comilla y el or puede haber ) o comentarios /**/ (sqlmap los usa);
    # - el comentario SQL (-- o #) solo cuenta al FINAL del valor (admin'--, ' #, '-- -);
    # - drop/delete/insert/update tras ; solo con su palabra SQL (table, from, into, set).
    ("sqli", 5, r"'(\s|\)|/\*[^*]{0,30}\*/)*(or|and)(\s|\(|/\*[^*]{0,30}\*/)+['\"\w]+\s*[=<>]"
                r"|'(\s|\)|/\*[^*]{0,30}\*/)*(or|and)(\s|/\*[^*]{0,30}\*/)+\d+\s*(--|#|;|&|\n|$)"
                r"|'(\s|\))*order\s+by\s+\d"
                r"|union(\s|/\*[^*]*\*/)+(all\s+)?select|information_schema|sleep\s*\(\s*\d|benchmark\s*\("
                r"|;\s*(drop\s+(table|database)|delete\s+from|insert\s+into|update\s+\w+\s+set)\b"
                r"|'(\s|\))*(--|#)(\s*-|\s+\w{1,8})?\s*(&|\n|$)"
                r"|\bor\s+1\s*=\s*1"),
    # [^<>] (y no [^>]) para que "<a<a<a..." no tarde segundos (backtracking cuadrático).
    ("xss", 5, r"<\s*script|javascript\s*:|<[a-z/][^<>]*[\s/]on\w+\s*=|<\s*(svg|iframe|img)[^<>]*>|document\.cookie|alert\s*\("),
    # ../ solo al principio de un valor o de un segmento de ruta (f=../x, /static/../x).
    # Así "(ver ../ arriba)" o "llegó.../" en una reseña no cuentan.
    ("traversal", 5, r"(?<![^=/\\?&:\n])\.\.[/\\]|/etc/passwd|/etc/shadow|c:\\windows|win\.ini"),
    # (?!\s*=) evita marcar parámetros normales como &id=5 o &cat=bebidas
    ("cmdi", 5, r"[;&|]\s*(ls|cat|id|whoami|uname|curl|wget|nc|bash|sh|ping)\b(?!\s*=)|\$\([^()]*\)|`[^`]+`"),
    ("ssrf", 4, r"(https?://)?(169\.254\.169\.254|localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])"),
]
PATRONES = [(t, p, re.compile(r, re.I | re.S)) for t, p, r in PATRONES]

RUTAS_SENSIBLES = re.compile(
    # /admin no está en la lista: la tienda tiene un panel de admin legítimo
    r"/\.env|/\.git|/\.ds_store|/wp-(admin|login)|/phpmyadmin|/backup|\.sql$|\.bak$|/config\.|/server-status|/actuator",
    re.I,
)
SCANNERS = re.compile(r"sqlmap|nikto|nuclei|gobuster|dirbuster|ffuf|wfuzz|masscan|nmap|zgrab|acunetix|burp|owasp zap|hydra|fuzz faster u fool|wpscan|feroxbuster|whatweb|commix", re.I)

CAMPOS_PRECIO = re.compile(r"[\"']?(price|precio|total|amount|monto|discount|descuento)[\"']?\s*[:=]", re.I)
CANTIDAD_NEGATIVA = re.compile(r"[\"']?(quantity|qty|cantidad|amount|monto|price|precio|total)[\"']?\s*[:=]\s*[\"']?-\d", re.I)
# \b evita marcar campos normales que contienen "rol", como control=
CAMPOS_ADMIN = re.compile(r"\b(role|rol|is_?admin|admin|isStaff|is_superuser|permissions)\b[\"']?\s*[:=]", re.I)


def _decodificar(texto: str) -> str:
    """Decodifica URL-encoding dos veces (los atacantes suelen codificar doble)."""
    return unquote_plus(unquote_plus(texto))


def _jwt_sin_firma(auth: str) -> bool:
    try:
        token = auth.split()[-1]
        cabecera = token.split(".")[0]
        cabecera += "=" * (-len(cabecera) % 4)
        datos = json.loads(base64.urlsafe_b64decode(cabecera))
        return str(datos.get("alg", "")).lower() == "none"
    except Exception:
        return False


def analizar_peticion(metodo, ruta, query, headers, body: bytes):
    hallazgos = []
    cuerpo = body.decode("utf-8", errors="ignore")[:20000]
    texto = _decodificar(f"{ruta}?{query}\n{cuerpo}")
    # También miramos cookies y algunos headers donde se suelen esconder ataques
    extra = " ".join(headers.get(h, "") for h in ("cookie", "referer", "x-forwarded-host"))
    texto_total = texto + "\n" + _decodificar(extra)

    for tipo, puntos, patron in PATRONES:
        m = patron.search(texto_total)
        if m:
            # SSRF solo cuenta si aparece dentro de un parámetro, no en el path normal
            if tipo == "ssrf" and m.group(0) and "=" not in texto_total[: m.start()]:
                continue
            hallazgos.append(_h(tipo, puntos, m.group(0)))

    if RUTAS_SENSIBLES.search(ruta):
        hallazgos.append(_h("ruta_sensible", 3, ruta))

    ua = headers.get("user-agent", "")
    if SCANNERS.search(ua):
        hallazgos.append(_h("scanner", 4, ua))

    if metodo in ("POST", "PUT", "PATCH"):
        if CANTIDAD_NEGATIVA.search(texto):
            hallazgos.append(_h("precio", 5, CANTIDAD_NEGATIVA.search(texto).group(0)))
        elif CAMPOS_PRECIO.search(cuerpo) and re.search(r"cart|carrito|checkout|order|pedido|compra|pago|pay", ruta, re.I):
            hallazgos.append(_h("precio", 3, CAMPOS_PRECIO.search(cuerpo).group(0)))
        if CAMPOS_ADMIN.search(cuerpo):
            hallazgos.append(_h("mass_assignment", 4, CAMPOS_ADMIN.search(cuerpo).group(0)))

    auth = headers.get("authorization", "")
    if auth and _jwt_sin_firma(auth):
        hallazgos.append(_h("jwt_none", 5, auth[:60]))

    return hallazgos


# ---------------------------------------------------------------------------
# Reglas sobre la RESPUESTA de la tienda
# ---------------------------------------------------------------------------
ERRORES_SQL = re.compile(
    r"sqlite3?\.|OperationalError|SQL syntax|SQLSTATE|syntax error at or near|ORA-\d{5}|psycopg|PG::|mysql_fetch|unterminated quoted string|SequelizeDatabaseError|PrismaClient",
    re.I,
)
STACKTRACE = re.compile(
    r"Traceback \(most recent call last\)|Werkzeug Debugger|at [\w.<>]+ \([^)]+\.(js|ts):\d+:\d+\)|Exception in thread|java\.lang\.\w+Exception|Stack trace:|node_modules/",
)
SECRETOS = re.compile(
    r"[\"'](password|passwd|password_hash|hash|contraseña|secret|api_?key)[\"']\s*:\s*[\"'][^\"']{3,}|AKIA[0-9A-Z]{16}|sk_live_[0-9a-zA-Z]{10,}|ghp_[0-9a-zA-Z]{20,}|\$2[aby]\$\d{2}\$",
    re.I,
)
# Sin [^>]+ ni .*? sin tope: con "<<<<..." o "<script>" repetido tardaba segundos por petición.
SCRIPT_EN_PETICION = re.compile(r"<\s*script[^<>]*>.{0,1000}?<\s*/\s*script\s*>|<[^<>]+\son\w+\s*=[^<>]*>", re.I | re.S)


def analizar_respuesta(texto_peticion: str, status: int, tipo_contenido: str, body: bytes):
    hallazgos = []
    if not any(t in tipo_contenido for t in ("text", "json", "javascript", "xml")) and tipo_contenido:
        return hallazgos
    texto = body.decode("utf-8", errors="ignore")[:200000]

    m = ERRORES_SQL.search(texto)
    if m:
        hallazgos.append(_h("fuga_error_sql", 4, m.group(0)))
    m = STACKTRACE.search(texto)
    if m:
        hallazgos.append(_h("fuga_stacktrace", 2, m.group(0)))
    m = SECRETOS.search(texto)
    if m:
        hallazgos.append(_h("fuga_secreto", 5, m.group(0)))

    if "html" in tipo_contenido:
        for payload in SCRIPT_EN_PETICION.findall(_decodificar(texto_peticion[:60000])):
            if isinstance(payload, str) and len(payload) > 8 and payload in texto:
                hallazgos.append(_h("xss_reflejado", 6, payload))
                break
    return hallazgos


# ---------------------------------------------------------------------------
# Reglas de comportamiento (miran varias peticiones de la misma IP)
# ---------------------------------------------------------------------------
class Comportamiento:
    def __init__(self):
        self.peticiones = defaultdict(deque)        # ip -> tiempos
        self.logins_fallidos = defaultdict(deque)   # ip -> tiempos
        self.ids_vistos = defaultdict(dict)         # (ip, ruta_base) -> {id: tiempo}
        self.avisado = {}                           # (ip, tipo) -> tiempo del último aviso
        self._ultima_limpieza = 0.0

    # Cada tanto se borran las IPs y rutas sin actividad reciente. Sin esto los
    # diccionarios crecen con cada IP o ruta distinta (/x1/1, /x2/1...) que manda un
    # escáner y la memoria del servidor sube sin parar.
    LIMPIAR_CADA = 60
    MAX_RUTA_BASE = 200

    def _limpiar_viejas(self, ahora):
        if ahora - self._ultima_limpieza < self.LIMPIAR_CADA:
            return
        self._ultima_limpieza = ahora
        for tabla, ventana in ((self.peticiones, 10), (self.logins_fallidos, 60)):
            for k in [k for k, cola in tabla.items() if not cola or ahora - cola[-1] > ventana]:
                del tabla[k]
        for k in [k for k, v in self.ids_vistos.items() if not v or ahora - max(v.values()) > 60]:
            del self.ids_vistos[k]
        for k in [k for k, t in self.avisado.items() if ahora - t > 30]:
            del self.avisado[k]

    @staticmethod
    def _limpiar(cola, ventana, ahora):
        while cola and ahora - cola[0] > ventana:
            cola.popleft()

    def _avisar_una_vez(self, ip, tipo, ahora, cada=30):
        clave = (ip, tipo)
        if ahora - self.avisado.get(clave, 0) > cada:
            self.avisado[clave] = ahora
            return True
        return False

    def analizar(self, ip, metodo, ruta, status):
        ahora = time.time()
        hallazgos = []
        self._limpiar_viejas(ahora)

        cola = self.peticiones[ip]
        cola.append(ahora)
        self._limpiar(cola, 10, ahora)
        if len(cola) > 60 and self._avisar_una_vez(ip, "flood", ahora):
            hallazgos.append(_h("flood", 3, f"{len(cola)} peticiones en 10 segundos"))

        if metodo == "POST" and re.search(r"login|signin|auth|sesion|ingresar", ruta, re.I) and status in (400, 401, 403):
            fallos = self.logins_fallidos[ip]
            fallos.append(ahora)
            self._limpiar(fallos, 60, ahora)
            if len(fallos) >= 5 and self._avisar_una_vez(ip, "fuerza_bruta", ahora):
                hallazgos.append(_h("fuerza_bruta", 5, f"{len(fallos)} logins fallidos en 1 minuto"))

        # IDOR: la misma IP pide muchos ids distintos de la misma ruta (/pedidos/1, /pedidos/2...)
        m = re.match(r"^(.*?/)(\d+)(/.*)?$", ruta)
        if m:
            base = (m.group(1) + "{id}" + (m.group(3) or ""))[: self.MAX_RUTA_BASE]
            vistos = self.ids_vistos[(ip, base)]
            vistos[m.group(2)] = ahora
            for k in [k for k, t in vistos.items() if ahora - t > 60]:
                del vistos[k]
            if len(vistos) >= 5 and self._avisar_una_vez(ip, "idor:" + base, ahora):
                hallazgos.append(_h("idor", 4, f"{len(vistos)} ids distintos en {base} en 1 minuto"))

        return hallazgos
