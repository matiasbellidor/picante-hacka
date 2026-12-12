"""Política del portero: modo sombra, marcas por IP + navegador y puntaje de sospecha.

portero.py la llama en dos momentos, sin cambiar sus reglas (reglas.py):

    destino, extra = politica.destino(ip, ua, decision)      # antes de reenviar
    extra = politica.puntuar(ip, ua, metodo, ruta, environ, decision, status)   # después

1. MODO (PORTERO_MODO = sombra | activo; por defecto SOMBRA, el freno de mano).
   - sombra: se calcula todo igual y se anota lo que HUBIERA hecho ("destino_sombra"),
     pero la visita va SIEMPRE a la tienda real.
   - activo: se desvía a la copia de verdad.
   Un valor que no se entiende cuenta como sombra (y se avisa).

2. MARCA SEGURA: se marca la pareja (IP, User-Agent), nunca la IP sola. Detrás del wifi
   de la sede muchos comparten la IP pública: marcar a un atacante no puede mandar a la
   copia al juez de al lado. La marca vence (PORTERO_MARCA_MINUTOS, 30 por defecto) y se
   renueva si sigue atacando. La guarda memoria.py.

3. PUNTAJE (siempre en sombra, también en modo activo): las señales dudosas suman puntos
   por (IP, User-Agent) en la misma ventana de tiempo. Solo se anota
   "sospechoso (N puntos)" en decisiones.jsonl para estudiarlo: NUNCA desvía.
   Señales:
   - etiquetas dudosas de las reglas (idor, cmdi, ssrf, precio...)
   - enumeración: muchos ids distintos de la misma ruta privada en poco tiempo
   - varios ids que dan 403/404 en poco tiempo (ids ajenos)
   - webhook de pago sin X-Firma o rechazado (firma inválida)
   - X-Forwarded-For puesto por el cliente
   - herramienta que no es navegador (curl, python-requests...; o sin Sec-Fetch-* ni
     Accept-Language) pidiendo rutas internas (/admin*, pagar-simulado, webhook)

4. ENUMERACIÓN FUERTE (enumeracion.py): la única señal del puntaje que además MARCA.
   Si en 60 s el (IP, User-Agent) pide 8 ids distintos de /pedidos/<n> o /admin/..., o junta
   15 respuestas 404, suma puntos fuertes y:
   - activo: se marca (IP + navegador) como atacante; lo siguiente va a la copia.
   - sombra: solo se anota "marcaria": "enumeracion" (no se marca ni se desvía).
   La lista blanca nunca se marca.
"""

import os
import re
import sys
import threading
import time
from collections import OrderedDict, deque

from portero.enumeracion import DetectorEnumeracion
from portero.reglas import COPIA, REAL

SOMBRA = "sombra"
ACTIVO = "activo"

# --- Puntaje -------------------------------------------------------------------------

UMBRAL_SOSPECHOSO = 4
MAX_VISITANTES = 10_000          # (ip, ua) recordados para el puntaje; al pasarse, los más viejos

PUNTOS_ETIQUETA = {"idor": 2, "cmdi": 2, "ssrf": 2, "jwt_none": 2, "precio": 1, "mass_assignment": 1}
PUNTOS_ETIQUETA_OTRA = 1
PUNTOS = {
    "enumeracion": 3,
    "ids_ajenos": 3,
    "webhook_sin_firma": 3,
    "webhook_firma_invalida": 3,
    "xff_del_cliente": 2,
    "herramienta_a_ruta_interna": 4,
    "sin_cookies_a_ruta_interna": 2,
    "enumeracion_ids": 8,          # fuertes: además marcan (ver punto 4)
    "muchos_404": 8,
}

ENUMERACION_IDS = 5              # ids distintos de la misma ruta...
AJENOS_IDS = 3                   # ...o respuestas 403/404 a rutas con id...
VENTANA_IDS = 120                # ...dentro de estos segundos

# Rutas con id que son públicas o del propio carrito: recorrer varias es navegar, no enumerar.
PUBLICAS_CON_ID = ("/productos/", "/carrito/", "/resenas/", "/static/")
CON_ID = re.compile(r"^(.*?/)(\d{1,9})(/.*)?$")

WEBHOOK = "/pedidos/webhook-pago"
RUTA_INTERNA = re.compile(r"^/admin(/|$)|^/pedidos/\d+/pagar-simulado/?$|^/pedidos/webhook-pago/?$", re.I)
FIRMA_VALIDA = re.compile(r"^[0-9a-f]{64}$")
HERRAMIENTA = re.compile(
    r"curl|wget|python-requests|python-urllib|python-httpx|aiohttp|go-http-client|okhttp|java/|"
    r"libwww|node-fetch|axios|undici|postmanruntime|insomnia|httpie|powershell|ruby|perl",
    re.I,
)


def _aviso(texto):
    print(f"AVISO: {texto}", file=sys.stderr)


def modo_de_entorno():
    """PORTERO_MODO: 'activo' desvía; cualquier otra cosa (o nada) es 'sombra'."""
    valor = (os.environ.get("PORTERO_MODO", "") or "").strip().lower()
    if valor in ("", SOMBRA):
        return SOMBRA
    if valor == ACTIVO:
        return ACTIVO
    _aviso(f"PORTERO_MODO={valor!r} no se entiende (sombra o activo): queda en SOMBRA, no desvía a nadie")
    return SOMBRA


def es_herramienta(environ):
    """True si no parece un navegador: User-Agent de herramienta o vacío, o sin ningún
    Sec-Fetch-* ni Accept-Language (todos los navegadores actuales mandan alguno)."""
    ua = environ.get("HTTP_USER_AGENT", "")
    if not ua.strip() or HERRAMIENTA.search(ua):
        return True
    tiene_sec_fetch = any(v for k, v in environ.items() if k.startswith("HTTP_SEC_FETCH_"))
    return not tiene_sec_fetch and not environ.get("HTTP_ACCEPT_LANGUAGE")


def _base_e_id(ruta):
    """('/pedidos/{id}', '5') para rutas privadas con id; None para las públicas o sin id."""
    if ruta.lower().startswith(PUBLICAS_CON_ID):
        return None
    encontrado = CON_ID.match(ruta)
    if not encontrado:
        return None
    return encontrado.group(1) + "{id}" + (encontrado.group(3) or ""), encontrado.group(2)


class _Visitante:
    """Lo que se recuerda de un (ip, ua) para el puntaje."""

    __slots__ = ("puntos", "ids", "ajenos")

    def __init__(self):
        self.puntos = deque()   # (hora, puntos)
        self.ids = deque()      # (hora, base, id)
        self.ajenos = deque()   # (hora, base, id)


class Politica:
    def __init__(self, memoria, proxies=0, modo=None):
        self.memoria = memoria
        self.proxies = max(0, int(proxies))
        self.modo = modo if modo in (SOMBRA, ACTIVO) else modo_de_entorno()
        self.ventana = memoria.segundos   # el puntaje dura lo mismo que una marca
        self.reloj = time.time
        self.candado = threading.Lock()
        self.visitantes = OrderedDict()   # (ip, ua) -> _Visitante
        self.enumeracion = DetectorEnumeracion()

    # --- 1 y 2: modo y marcas ---------------------------------------------------

    def marcado(self, ip, ua):
        return self.memoria.marcado(ip, ua)

    def destino(self, ip, ua, decision):
        """Destino final según el modo, y marca (ip, ua) si hubo una señal segura.
        Devuelve (destino, campos extra para decisiones.jsonl)."""
        if decision["seguras"] and decision["motivo"] in ("ataque", "ip_marcada"):
            self.memoria.marcar(ip, ua, decision["seguras"])   # marca nueva o renueva la vigente
        if self.modo == ACTIVO:
            return decision["destino"], {"modo": ACTIVO}
        return REAL, {"modo": SOMBRA, "destino_sombra": decision["destino"]}

    # --- 3: puntaje --------------------------------------------------------------

    def _senales(self, metodo, ruta, environ, decision, status):
        senales = []
        es_webhook = metodo == "POST" and ruta.rstrip("/").lower() == WEBHOOK
        for etiqueta in decision["etiquetas"]:
            if etiqueta == "precio" and es_webhook:
                continue   # el aviso de pago lleva "monto" siempre: ahí no es señal
            if etiqueta not in decision["seguras"]:
                senales.append((etiqueta, PUNTOS_ETIQUETA.get(etiqueta, PUNTOS_ETIQUETA_OTRA)))

        xff = [p for p in environ.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(xff) > self.proxies:
            senales.append(("xff_del_cliente", PUNTOS["xff_del_cliente"]))

        if es_webhook:
            firma = environ.get("HTTP_X_FIRMA", "").strip()
            if not firma:
                senales.append(("webhook_sin_firma", PUNTOS["webhook_sin_firma"]))
            elif not FIRMA_VALIDA.match(firma.lower()) or status == 400:
                senales.append(("webhook_firma_invalida", PUNTOS["webhook_firma_invalida"]))

        if RUTA_INTERNA.search(ruta) and es_herramienta(environ):
            senales.append(("herramienta_a_ruta_interna", PUNTOS["herramienta_a_ruta_interna"]))
            if not environ.get("HTTP_COOKIE"):
                senales.append(("sin_cookies_a_ruta_interna", PUNTOS["sin_cookies_a_ruta_interna"]))
        return senales

    def _visitante(self, clave):
        visitante = self.visitantes.get(clave)
        if visitante is None:
            while len(self.visitantes) >= MAX_VISITANTES:
                self.visitantes.popitem(last=False)
            visitante = self.visitantes[clave] = _Visitante()
        else:
            self.visitantes.move_to_end(clave)
        return visitante

    @staticmethod
    def _cruza(cola, base, umbral):
        """True cuando los ids distintos de esa base llegan a umbral, 2*umbral, 3*umbral..."""
        distintos = {i for _h, b, i in cola if b == base}
        return len(distintos) >= umbral and len(distintos) % umbral == 0 and \
            sum(1 for _h, b, i in cola if b == base and i == cola[-1][2]) == 1

    def puntuar(self, ip, ua, metodo, ruta, environ, decision, status):
        """Suma las señales de esta visita al (ip, ua). Nunca cambia el destino.
        Devuelve los campos extra para decisiones.jsonl (vacío si no hay puntos)."""
        clave = (ip, ua)
        ahora = self.reloj()
        senales = self._senales(metodo, ruta, environ, decision, status)
        fuertes = self.enumeracion.registrar(ip, ua, ruta, status)
        senales += [(nombre, PUNTOS[nombre]) for nombre in fuertes]
        with self.candado:
            visitante = self._visitante(clave)
            base_id = _base_e_id(ruta)
            if base_id:
                base, numero = base_id
                for cola in (visitante.ids, visitante.ajenos):
                    while cola and cola[0][0] < ahora - VENTANA_IDS:
                        cola.popleft()
                visitante.ids.append((ahora, base, numero))
                if self._cruza(visitante.ids, base, ENUMERACION_IDS):
                    senales.append(("enumeracion", PUNTOS["enumeracion"]))
                if status in (403, 404):
                    visitante.ajenos.append((ahora, base, numero))
                    if self._cruza(visitante.ajenos, base, AJENOS_IDS):
                        senales.append(("ids_ajenos", PUNTOS["ids_ajenos"]))

            while visitante.puntos and visitante.puntos[0][0] < ahora - self.ventana:
                visitante.puntos.popleft()
            for _nombre, puntos in senales:
                visitante.puntos.append((ahora, puntos))
            total = sum(p for _h, p in visitante.puntos)
            if not total and not (visitante.ids or visitante.ajenos):
                del self.visitantes[clave]   # nada que recordar
        if not total:
            return {}
        extra = {"puntos": total}
        if senales:
            extra["senales"] = [nombre for nombre, _p in senales]
        if total >= UMBRAL_SOSPECHOSO:
            extra["sospecha"] = f"sospechoso ({total} puntos)"
        if fuertes and decision["motivo"] != "lista_blanca":
            if self.modo == ACTIVO:
                self.memoria.marcar(ip, ua, ["enumeracion"] + fuertes)
                extra["marcado"] = "enumeracion"
            else:
                extra["marcaria"] = "enumeracion"   # sombra: solo se anota
        return extra
