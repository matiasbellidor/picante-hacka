"""Detector de enumeración: alguien que recorre ids ajenos o prueba rutas a ciegas.

Por visitante (la misma clave que la marca: IP + User-Agent) mira una ventana deslizante
(60 s por defecto) y avisa cuando, dentro de la ventana:
- pide PORTERO_ENUM_IDS (8) objetivos DISTINTOS entre /pedidos/<n> (cuenta el número n,
  así /pedidos/5 y /pedidos/5/pagar son el mismo) y /admin/... (cuenta cada ruta), o
- junta PORTERO_ENUM_404 (15) respuestas 404 (sin contar las que pide solo el navegador:
  /favicon.ico, /apple-touch-icon*.png, /.well-known/...).

Un cliente normal mira sus pocos pedidos (3, 4...) y el catálogo (/productos/<n> no cuenta):
no llega nunca. Quien prueba /pedidos/1, /pedidos/2, /pedidos/3... sí.

Al avisar se borra lo juntado de ese visitante: para volver a avisar tiene que juntar el
umbral de nuevo. Qué se hace con el aviso (puntos, marca o solo anotar) lo decide politica.py.

Memoria acotada (no sirve para llenar la RAM del portero):
- Solo se recuerda a quien pidió algo que cuenta (un id o un 404). El resto no ocupa nada.
- Por visitante se guarda como mucho "umbral" cosas (al llegar se borra).
- Como mucho PORTERO_ENUM_MAX_VISITANTES visitantes (10.000); al pasarse se olvidan los
  que hace más tiempo que no aparecen. Los que no aparecieron en toda la ventana se
  limpian solos en cada visita.
- IP, User-Agent y rutas se recortan.

Variables de entorno (un valor raro o <= 0 vuelve al de por defecto, con aviso):
    PORTERO_ENUM_IDS             ids distintos de /pedidos/<n> o /admin/... (por defecto 8)
    PORTERO_ENUM_404             respuestas 404 (por defecto 15)
    PORTERO_ENUM_SEGUNDOS        largo de la ventana en segundos (por defecto 60)
    PORTERO_ENUM_MAX_VISITANTES  visitantes recordados como máximo (por defecto 10.000)
"""

import os
import re
import sys
import threading
import time
from collections import OrderedDict, deque

IDS_POR_DEFECTO = 8
NOT_FOUND_POR_DEFECTO = 15
SEGUNDOS_POR_DEFECTO = 60
MAX_VISITANTES_POR_DEFECTO = 10_000

MAX_IP = 45
MAX_UA = 200
MAX_RUTA = 100

PEDIDO = re.compile(r"^/pedidos/(\d{1,12})(?:/|$)")
ADMIN = re.compile(r"^/admin/.", re.I)
# Lo que pide el navegador solo, sin que el visitante haga nada: no cuenta como 404 buscado.
AUTOMATICAS = re.compile(r"^/(favicon\.ico|apple-touch-icon[\w.-]*\.png|\.well-known/)", re.I)


def _aviso(texto):
    print(f"AVISO: {texto}", file=sys.stderr)


def _numero_de_entorno(nombre, por_defecto, tipo=int):
    texto = (os.environ.get(nombre, "") or "").strip()
    if not texto:
        return por_defecto
    try:
        valor = tipo(texto)
    except ValueError:
        valor = 0
    if not valor > 0:
        _aviso(f"{nombre}={texto!r} no sirve; se usa {por_defecto}")
        return por_defecto
    return valor


def objetivo_de(ruta):
    """Qué cuenta como "id distinto": ('pedido', '5'), ('admin', '/admin/x') o None."""
    encontrado = PEDIDO.match(ruta)
    if encontrado:
        return "pedido", encontrado.group(1).lstrip("0") or "0"
    if ADMIN.match(ruta):
        return "admin", ruta.lower().rstrip("/")[:MAX_RUTA]
    return None


class _Visitante:
    __slots__ = ("ultima", "ids", "no_encontradas")

    def __init__(self):
        self.ultima = 0.0
        self.ids = {}                  # objetivo -> última vez que lo pidió
        self.no_encontradas = deque()  # horas de las respuestas 404


class DetectorEnumeracion:
    def __init__(self, umbral_ids=None, umbral_404=None, segundos=None, max_visitantes=None, reloj=None):
        self.umbral_ids = int(umbral_ids or _numero_de_entorno("PORTERO_ENUM_IDS", IDS_POR_DEFECTO))
        self.umbral_404 = int(umbral_404 or _numero_de_entorno("PORTERO_ENUM_404", NOT_FOUND_POR_DEFECTO))
        self.segundos = float(segundos or _numero_de_entorno("PORTERO_ENUM_SEGUNDOS", SEGUNDOS_POR_DEFECTO, float))
        self.max_visitantes = int(max_visitantes or _numero_de_entorno(
            "PORTERO_ENUM_MAX_VISITANTES", MAX_VISITANTES_POR_DEFECTO))
        self.reloj = reloj or time.time
        self.candado = threading.Lock()
        self.visitantes = OrderedDict()   # (ip, ua) -> _Visitante; el primero es el más viejo

    def __len__(self):
        return len(self.visitantes)

    def _limpiar(self, desde):
        """Olvida a los que no aparecieron en toda la ventana (están al principio)."""
        while self.visitantes:
            clave, visitante = next(iter(self.visitantes.items()))
            if visitante.ultima >= desde:
                break
            del self.visitantes[clave]

    def registrar(self, ip, ua, ruta, status):
        """Anota una visita ya respondida. Devuelve la lista de motivos si cruzó un umbral
        ('enumeracion_ids', 'muchos_404'), o [] si no."""
        objetivo = objetivo_de(ruta)
        no_encontrada = status == 404 and not AUTOMATICAS.match(ruta)
        ahora = self.reloj()
        desde = ahora - self.segundos
        with self.candado:
            self._limpiar(desde)
            if objetivo is None and not no_encontrada:
                return []
            clave = (str(ip)[:MAX_IP], str(ua or "")[:MAX_UA])
            visitante = self.visitantes.get(clave)
            if visitante is None:
                while len(self.visitantes) >= self.max_visitantes:
                    self.visitantes.popitem(last=False)
                visitante = self.visitantes[clave] = _Visitante()
            else:
                self.visitantes.move_to_end(clave)
            visitante.ultima = ahora

            for viejo in [o for o, hora in visitante.ids.items() if hora < desde]:
                del visitante.ids[viejo]
            while visitante.no_encontradas and visitante.no_encontradas[0] < desde:
                visitante.no_encontradas.popleft()

            motivos = []
            if objetivo is not None:
                visitante.ids[objetivo] = ahora
                if len(visitante.ids) >= self.umbral_ids:
                    motivos.append("enumeracion_ids")
            if no_encontrada:
                visitante.no_encontradas.append(ahora)
                if len(visitante.no_encontradas) >= self.umbral_404:
                    motivos.append("muchos_404")
            if motivos:
                del self.visitantes[clave]   # empieza de cero: avisa una vez por umbral juntado
            return motivos
