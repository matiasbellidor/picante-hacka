"""Panel del portero en la terminal: qué está pasando, en vivo y en español.

    python -m portero.estado              # una foto del estado
    python -m portero.estado --seguir     # se refresca cada 2 segundos (Ctrl+C para salir)

Muestra: el modo (SOMBRA: no desvía, "hubiera desviado N"; ACTIVO: desvía), visitas
totales, cuántas fueron a la tienda real y cuántas a la copia, las marcas (IP + navegador,
con motivo y hora), los sospechosos por puntaje, los ataques más vistos y las últimas 10
decisiones.

Lee (sin modificar nada):
    decisiones.jsonl   PORTERO_DECISIONES o --decisiones (por defecto portero/decisiones.jsonl)
    memoria de IPs     PORTERO_MEMORIA o --memoria      (por defecto portero/marcadas.db)
Si no hay memoria, las IPs marcadas se sacan de decisiones.jsonl.

Todo lo que viene del visitante (ruta, User-Agent...) se limpia antes de mostrarlo:
un atacante no puede meter códigos de control en la terminal del panel.
"""

import argparse
import json
import os
import shutil
import sys
import time
from collections import Counter, OrderedDict, deque
from datetime import datetime

from portero.memoria import leer_archivo
from portero.politica import ACTIVO, SOMBRA, modo_de_entorno
from portero.reglas import ETIQUETAS_SEGURAS

try:
    from tienda.reglas_vigia import CATALOGO
except ImportError:   # el panel funciona igual, con los nombres cortos
    CATALOGO = {}

CARPETA = os.path.dirname(os.path.abspath(__file__))

ULTIMAS = 10          # decisiones que se muestran
TOP_ATAQUES = 6
MAX_IPS_EN_PANTALLA = 10
MAX_LINEA_LEIDA = 64 * 1024   # una línea más larga que esto no es del portero: se salta
BLOQUE = 4 * 1024 * 1024

MOTIVOS = {
    "normal": "normal",
    "ataque": "ATAQUE",
    "ip_marcada": "ya marcada",
    "lista_blanca": "lista blanca",
    "cuerpo_muy_grande": "muy grande",
}

# Etiquetas propias del portero que no están en el catálogo del Vigía.
NOMBRES_PROPIOS = {"id_gigante": "Id absurdo en la ruta (10 dígitos o más)"}

# --- Colores (solo si la salida es una terminal) -------------------------------------

ESTILOS = {
    "titulo": "1;97;44", "seccion": "1;96", "negrita": "1", "tenue": "2",
    "real": "1;92", "copia": "1;91", "ninguno": "1;93", "ataque": "1;91", "aviso": "33",
}


class Pantalla:
    def __init__(self, ancho, color):
        self.ancho = max(40, ancho)
        self.color = color
        self.lineas = []

    def pintar(self, texto, estilo):
        if not (self.color and estilo):
            return texto
        return f"\x1b[{ESTILOS[estilo]}m{texto}\x1b[0m"

    def linea(self, *partes):
        """partes: textos o (texto, estilo). Se corta al ancho de la terminal."""
        salida, usado = [], 0
        for parte in partes:
            texto, estilo = (parte, None) if isinstance(parte, str) else parte
            if usado + len(texto) > self.ancho:
                texto = texto[: max(0, self.ancho - usado - 1)] + "…"
            salida.append(self.pintar(texto, estilo))
            usado += len(texto)
            if usado >= self.ancho:
                break
        self.lineas.append("".join(salida))

    def blanco(self):
        self.lineas.append("")

    def texto(self):
        return "\n".join(self.lineas)


def limpio(valor, largo=None):
    """Texto seguro para la terminal: sin códigos de control (ni ESC, ni saltos de línea)."""
    texto = "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in str(valor))
    if largo is not None and len(texto) > largo:
        texto = texto[: max(0, largo - 1)] + "…"
    return texto


def hora_corta(iso, con_fecha=False):
    try:
        momento = datetime.fromisoformat(str(iso))
    except ValueError:
        return limpio(iso, 14)
    return momento.strftime("%d/%m %H:%M:%S" if con_fecha else "%H:%M:%S")


def nombre_ataque(etiqueta):
    return CATALOGO.get(etiqueta, {}).get("nombre", NOMBRES_PROPIOS.get(etiqueta, etiqueta))


def miles(numero):
    return f"{numero:,}".replace(",", ".")


# --- Leer decisiones.jsonl (de a poco: en --seguir solo se lee lo nuevo) -------------

class Resumen:
    def __init__(self):
        self._reiniciar()

    def _reiniciar(self):
        self.posicion = 0
        self.inodo = None
        self.total = 0
        self.destinos = Counter()
        self.etiquetas = Counter()
        self.ips_atacantes = set()
        self.marcadas = OrderedDict()   # ip -> {ip, hora, motivo}: primera vez que atacó
        self.ultimas = deque(maxlen=ULTIMAS)
        self.ilegibles = 0
        self.modo = None          # el de la última decisión anotada (sombra / activo)
        self.hubiera = 0          # en sombra: visitas que hubieran ido a la copia
        self.sospechosos = {}     # (ip, ua) -> "sospechoso (N puntos)", solo anotados

    def leer(self, archivo):
        """Suma las líneas nuevas del archivo. Si el archivo se rotó o achicó, empieza de cero."""
        try:
            datos = os.stat(archivo)
        except OSError:
            self._reiniciar()
            return False
        if datos.st_ino != self.inodo or datos.st_size < self.posicion:
            self._reiniciar()
            self.inodo = datos.st_ino
        with open(archivo, "rb") as entrada:
            entrada.seek(self.posicion)
            while True:   # de a bloques, para no cargar un archivo enorme de una vez
                bloque = entrada.read(BLOQUE)
                fin = bloque.rfind(b"\n")
                if fin < 0:
                    if len(bloque) < BLOQUE:
                        return True   # la línea que se está escribiendo todavía no terminó
                    self.posicion += len(bloque)   # una "línea" gigante: no es del portero
                    self.ilegibles += 1
                    continue
                for crudo in bloque[:fin].split(b"\n"):
                    if crudo.strip():
                        self._sumar(crudo)
                self.posicion += fin + 1
                entrada.seek(self.posicion)

    def _sumar(self, crudo):
        if len(crudo) > MAX_LINEA_LEIDA:
            self.ilegibles += 1
            return
        try:
            entrada = json.loads(crudo.decode("utf-8", errors="replace"))
        except ValueError:
            self.ilegibles += 1
            return
        if not isinstance(entrada, dict):
            self.ilegibles += 1
            return
        self.total += 1
        destino = entrada.get("destino")
        self.destinos[destino if destino in ("real", "copia") else "ninguno"] += 1
        etiquetas = [e for e in entrada.get("etiquetas") or [] if isinstance(e, str)]
        self.etiquetas.update(etiquetas)
        ip = str(entrada.get("ip", "?"))
        if entrada.get("modo") in (SOMBRA, ACTIVO):
            self.modo = entrada["modo"]
        if entrada.get("destino_sombra") == "copia" and destino != "copia":
            self.hubiera += 1
        if isinstance(entrada.get("sospecha"), str):
            self.sospechosos[(ip, str(entrada.get("ua", "")))] = entrada["sospecha"]
        if entrada.get("motivo") == "ataque":
            self.ips_atacantes.add(ip)
            if ip not in self.marcadas:
                seguras = [e for e in entrada.get("seguras") or [] if isinstance(e, str)]
                self.marcadas[ip] = {"ip": ip, "hora": entrada.get("hora", ""), "motivo": ", ".join(seguras)}
        self.ultimas.append(entrada)


# --- Armar la pantalla ------------------------------------------------------------------

def barra(cantidad, maximo, largo):
    if maximo <= 0 or cantidad <= 0:
        return ""
    return "█" * max(1, round(largo * cantidad / maximo))


def armar(resumen, marcadas, fuente_marcadas, ancho=100, color=False, archivo="", ahora=None):
    """Devuelve el texto del panel. marcadas: [{ip, hora, motivo}] de la más vieja a la más nueva."""
    p = Pantalla(ancho, color)
    ahora = ahora or datetime.now()
    regla = "═" * p.ancho

    p.linea((regla, "tenue"))
    titulo = " PORTERO · estado en vivo "
    reloj = ahora.strftime("%H:%M:%S ")
    p.linea((titulo + " " * max(1, p.ancho - len(titulo) - len(reloj)) + reloj, "titulo"))
    p.linea((regla, "tenue"))
    modo = resumen.modo or modo_de_entorno()
    if modo == SOMBRA:
        p.linea("  Modo: ", ("SOMBRA", "ninguno"), ("  no desvía a nadie, solo anota · ", "tenue"),
                (f"hubiera desviado {miles(resumen.hubiera)}", "negrita"))
    else:
        p.linea("  Modo: ", ("ACTIVO", "copia"), ("  los atacantes van a la copia", "tenue"))
    if resumen.sospechosos:
        p.linea(("  Sospechosos por puntaje: ", "tenue"), (miles(len(resumen.sospechosos)), "negrita"),
                ("  (solo se anotan, nunca se desvían)", "tenue"))
    p.blanco()

    # 1) Visitas
    total = resumen.total
    p.linea("  Visitas totales:  ", (miles(total), "negrita"))
    filas = [("real", "→ a la tienda REAL ", "clientes normales"),
             ("copia", "→ a la tienda COPIA", "atacantes (datos falsos)")]
    if resumen.destinos["ninguno"]:
        filas.append(("ninguno", "→ rechazadas      ", "muy grandes o con error"))
    largo_barra = max(5, min(30, p.ancho - 60))
    for clave, nombre, nota in filas:
        cantidad = resumen.destinos[clave]
        porcentaje = f"{100 * cantidad / total:3.0f}%" if total else "  -%"
        p.linea(f"    {nombre}  ", (f"{miles(cantidad):>7}", clave), f"  {porcentaje}  ",
                (f"{barra(cantidad, total, largo_barra):<{largo_barra}}", clave), (f"  {nota}", "tenue"))
    if not total:
        p.linea(("    Todavía no hay visitas anotadas", "aviso"),
                (f" ({limpio(archivo, 60)})" if archivo else "", "tenue"))
    p.blanco()

    # 2) IPs marcadas
    p.linea((f"  IPs MARCADAS: {miles(len(marcadas))}", "seccion"),
            ("  (IP + navegador: van a la copia" if modo == ACTIVO else
             "  (IP + navegador: en sombra solo se anotan", "tenue"),
            (" · guardadas, sobreviven reinicios)" if fuente_marcadas == "memoria" else
             " · sacadas de decisiones.jsonl)", "tenue"))
    if marcadas:
        p.linea(("    IP                     Desde            Por qué", "tenue"))
        for marca in list(reversed(marcadas))[:MAX_IPS_EN_PANTALLA]:
            motivos = [m.strip() for m in str(marca.get("motivo", "")).split(",") if m.strip()]
            por_que = ", ".join(nombre_ataque(m) for m in motivos) or "-"
            ua = str(marca.get("ua", "") or "")
            p.linea("    ", (f"{limpio(marca.get('ip', '?'), 22):<22}", "copia"), " ",
                    f"{hora_corta(marca.get('hora', ''), con_fecha=True):<16} ", limpio(por_que),
                    (f"  · {limpio(ua, 40)}" if ua else "", "tenue"))
        if len(marcadas) > MAX_IPS_EN_PANTALLA:
            p.linea((f"    … y {miles(len(marcadas) - MAX_IPS_EN_PANTALLA)} más", "tenue"))
    else:
        p.linea(("    Ninguna por ahora", "tenue"))
    p.blanco()

    # 3) Top ataques
    p.linea(("  ATAQUES MÁS VISTOS", "seccion"), ("  (visitas con esa señal)", "tenue"))
    top = resumen.etiquetas.most_common(TOP_ATAQUES)
    if top:
        maximo = top[0][1]
        for etiqueta, cantidad in top:
            efecto = ("desvía a la copia", "copia") if etiqueta in ETIQUETAS_SEGURAS else ("solo se anota", "tenue")
            p.linea(f"    {limpio(nombre_ataque(etiqueta), 38):<38} ", (f"{miles(cantidad):>6} ", "negrita"),
                    (f"{barra(cantidad, maximo, 12):<12} ", "ataque"), efecto)
    else:
        p.linea(("    Ninguno por ahora", "tenue"))
    p.blanco()

    # 4) Últimas decisiones
    p.linea((f"  ÚLTIMAS {ULTIMAS} DECISIONES", "seccion"), ("  (la más nueva arriba)", "tenue"))
    if resumen.ultimas:
        for entrada in reversed(resumen.ultimas):
            destino = entrada.get("destino")
            estilo = destino if destino in ("real", "copia") else "ninguno"
            pedido = str(entrada.get("ruta", ""))
            params = entrada.get("params") or []
            if isinstance(params, list) and params:
                pedido += "?" + "&".join(f"{par[0]}={par[1]}" for par in params
                                         if isinstance(par, list) and len(par) == 2)
            motivo = MOTIVOS.get(entrada.get("motivo"), limpio(entrada.get("motivo", ""), 12))
            etiquetas = [e for e in entrada.get("seguras") or entrada.get("etiquetas") or [] if isinstance(e, str)]
            p.linea(f"    {hora_corta(entrada.get('hora', ''))}  ",
                    f"{limpio(entrada.get('ip', '?'), 15):<15} ",
                    f"{limpio(entrada.get('metodo', ''), 6):<6} ",
                    (f"→ {limpio(str(destino or 'ninguno').upper(), 7):<7}", estilo), " ",
                    ("(sombra: COPIA) " if entrada.get("destino_sombra") == "copia" and destino != "copia"
                     else "", "copia"),
                    (f"{motivo:<12} ", "ataque" if entrada.get("motivo") == "ataque" else "tenue"),
                    limpio(pedido, 60),
                    (f"  [{limpio(', '.join(etiquetas), 40)}]" if etiquetas else "", "tenue"),
                    (f"  {limpio(entrada['sospecha'], 30)}" if isinstance(entrada.get("sospecha"), str) else "",
                     "aviso"))
    else:
        p.linea(("    Nada todavía", "tenue"))
    if resumen.ilegibles:
        p.blanco()
        p.linea((f"  (se saltaron {miles(resumen.ilegibles)} líneas que no se pudieron leer)", "aviso"))
    p.linea((regla, "tenue"))
    return p.texto()


# --- Programa ------------------------------------------------------------------------------

def marcadas_actuales(resumen, archivo_memoria):
    desde_memoria = leer_archivo(archivo_memoria)
    if desde_memoria is not None:
        return desde_memoria, "memoria"
    return list(resumen.marcadas.values()), "decisiones"


def argumentos(argv):
    lector = argparse.ArgumentParser(prog="python -m portero.estado",
                                     description="Panel del portero: visitas, IPs marcadas y ataques.")
    lector.add_argument("--seguir", action="store_true", help="refrescar cada 2 segundos (Ctrl+C para salir)")
    lector.add_argument("--intervalo", type=float, default=2.0, help="segundos entre refrescos (con --seguir)")
    lector.add_argument("--decisiones", default=os.environ.get("PORTERO_DECISIONES")
                        or os.path.join(CARPETA, "decisiones.jsonl"), help="archivo decisiones.jsonl")
    lector.add_argument("--memoria", default=os.environ.get("PORTERO_MEMORIA")
                        or os.path.join(CARPETA, "marcadas.db"), help="archivo de IPs marcadas")
    lector.add_argument("--sin-color", action="store_true", help="sin colores (también con NO_COLOR)")
    return lector.parse_args(argv)


def main(argv=None):
    opciones = argumentos(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    color = sys.stdout.isatty() and not opciones.sin_color and not os.environ.get("NO_COLOR")
    resumen = Resumen()

    def foto():
        resumen.leer(opciones.decisiones)
        marcadas, fuente = marcadas_actuales(resumen, opciones.memoria)
        ancho = shutil.get_terminal_size((100, 30)).columns
        return armar(resumen, marcadas, fuente, ancho=ancho, color=color, archivo=opciones.decisiones)

    if not opciones.seguir:
        print(foto())
        return 0
    sys.stdout.write("\x1b[2J")   # pantalla limpia al empezar
    try:
        while True:
            pantalla = foto()
            # Arriba a la izquierda, se pisa cada línea y se borra lo que sobra (sin parpadeo).
            sys.stdout.write("\x1b[H" + pantalla.replace("\n", "\x1b[K\n") + "\x1b[K\x1b[J")
            sys.stdout.write("\n" + ("Refresca cada %g s · Ctrl+C para salir" % opciones.intervalo) + "\x1b[K")
            sys.stdout.flush()
            time.sleep(max(0.2, opciones.intervalo))
    except KeyboardInterrupt:
        print()
        return 0


if __name__ == "__main__":
    sys.exit(main())
