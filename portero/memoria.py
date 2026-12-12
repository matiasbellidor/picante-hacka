"""Memoria del portero: las marcas (IP + navegador) sobreviven a un reinicio y vencen.

Una marca es la pareja (IP, User-Agent), NUNCA la IP sola: en una sede o un wifi
compartido muchos salen por la misma IP pública, y marcar la IP mandaría a la copia a
todos los que están detrás (jueces incluidos). Cada marca vence a los
PORTERO_MARCA_MINUTOS (30 por defecto); si el atacante vuelve a atacar, se renueva.

Sin esto, al reiniciar el portero se olvidan los atacantes y vuelven a entrar a la
tienda real hasta que ataquen de nuevo. Con PORTERO_MEMORIA apuntando a un archivo,
cada marca se guarda ahí (SQLite, biblioteca estándar) y se carga al arrancar.

Se comporta como un set() de claves (ip, ua):  (ip, ua) in memoria, len(memoria),
memoria.add((ip, ua), motivo). Una clave que es solo un texto se toma como (ip, "")
(User-Agent vacío): nunca alcanza a otros navegadores de la misma IP.

Compatibilidad con archivos viejos: la tabla vieja "marcadas" (solo IP) no se toca ni
se usa para desviar (eran justamente las marcas peligrosas). Las marcas nuevas van a la
tabla "marcas". El panel lee la nueva si existe y, si no, la vieja.

Cuidados:
- Escritura segura entre threads: un candado propio y una sola conexión.
- Límite de tamaño (50.000 marcas por defecto): al pasarse, se olvidan las más viejas.
- Si el archivo no se puede abrir o escribir, se avisa por stderr y el portero sigue
  funcionando con la memoria en RAM (nunca se cae por esto).
- El archivo se crea con permisos 0o600 (solo el usuario que corre el portero).

Variables de entorno:
    PORTERO_MEMORIA        archivo SQLite de marcas. Vacío o sin definir = solo en RAM
                           (levantar.sh usa portero/marcadas.db).
    PORTERO_MEMORIA_MAX    cuántas marcas recordar como máximo (por defecto 50.000)
    PORTERO_MARCA_MINUTOS  minutos que dura una marca (por defecto 30)
"""

import os
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone

LIMITE_POR_DEFECTO = 50_000
MINUTOS_POR_DEFECTO = 30
MAX_IP = 45          # igual que portero.ip_de
MAX_UA = 200         # igual que lo que anota portero.py
MAX_MOTIVO = 200

ESQUEMA = """
CREATE TABLE IF NOT EXISTS marcas (
    orden  INTEGER PRIMARY KEY AUTOINCREMENT,
    ip     TEXT NOT NULL,
    ua     TEXT NOT NULL DEFAULT '',
    hora   TEXT NOT NULL,
    vence  REAL NOT NULL,
    motivo TEXT NOT NULL DEFAULT '',
    UNIQUE (ip, ua)
)
"""


def _ahora():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _aviso(texto):
    print(f"AVISO: {texto}", file=sys.stderr)


def _limite_de_entorno():
    try:
        return max(1, int(os.environ.get("PORTERO_MEMORIA_MAX", "") or LIMITE_POR_DEFECTO))
    except ValueError:
        _aviso("PORTERO_MEMORIA_MAX no es un número; se usa 50000")
        return LIMITE_POR_DEFECTO


def minutos_de_entorno():
    """PORTERO_MARCA_MINUTOS (por defecto 30). Un valor raro o <= 0 vuelve a 30."""
    texto = os.environ.get("PORTERO_MARCA_MINUTOS", "") or ""
    if not texto:
        return float(MINUTOS_POR_DEFECTO)
    try:
        minutos = float(texto)
    except ValueError:
        minutos = 0
    if not minutos > 0 or minutos > 7 * 24 * 60:
        _aviso(f"PORTERO_MARCA_MINUTOS={texto!r} no sirve; se usa {MINUTOS_POR_DEFECTO}")
        return float(MINUTOS_POR_DEFECTO)
    return minutos


def clave_de(clave):
    """(ip, ua) recortados. Un texto solo es (ip, "")."""
    if isinstance(clave, str):
        ip, ua = clave, ""
    else:
        ip, ua = clave
    return str(ip)[:MAX_IP], str(ua or "")[:MAX_UA]


class Memoria:
    """Marcas (ip, ua) en orden de llegada (la primera es la más vieja), con vencimiento."""

    def __init__(self, archivo=None, limite=None, minutos=None, reloj=None):
        self.archivo = archivo or None
        self.limite = max(1, int(limite)) if limite else _limite_de_entorno()
        self.segundos = 60 * (float(minutos) if minutos else minutos_de_entorno())
        self.reloj = reloj or time.time   # se puede cambiar en las pruebas
        self.candado = threading.RLock()
        self.marcas = OrderedDict()   # (ip, ua) -> (hora, motivo, vence)
        self.conexion = None
        if self.archivo:
            self._abrir_y_cargar()

    # --- Archivo --------------------------------------------------------------

    def _abrir_y_cargar(self):
        try:
            # Se crea con 0o600 antes de que SQLite lo abra (si ya existe, no se toca).
            os.close(os.open(self.archivo, os.O_RDWR | os.O_CREAT, 0o600))
            conexion = sqlite3.connect(self.archivo, check_same_thread=False, timeout=5)
            conexion.execute(ESQUEMA)
            with conexion:
                conexion.execute("DELETE FROM marcas WHERE vence <= ?", (self.reloj(),))
                # Si el archivo tenía más que el límite (bajaron PORTERO_MEMORIA_MAX), se recorta.
                conexion.execute(
                    "DELETE FROM marcas WHERE orden NOT IN (SELECT orden FROM marcas ORDER BY orden DESC LIMIT ?)",
                    (self.limite,),
                )
            filas = conexion.execute("SELECT ip, ua, hora, motivo, vence FROM marcas ORDER BY orden").fetchall()
            viejas = conexion.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'marcadas'"
            ).fetchone()[0]
            if viejas and conexion.execute("SELECT COUNT(*) FROM marcadas").fetchone()[0]:
                _aviso(f"{self.archivo} tiene marcas viejas solo por IP: se ignoran (ahora se marca IP + navegador)")
        except (OSError, sqlite3.Error) as error:
            _aviso(f"no se pudo usar la memoria {self.archivo} ({error}); las marcas quedan solo en RAM")
            self.archivo = None
            return
        for ip, ua, hora, motivo, vence in filas:
            if isinstance(ip, str) and ip:
                clave = clave_de((ip, ua if isinstance(ua, str) else ""))
                self.marcas[clave] = (str(hora or ""), str(motivo or "")[:MAX_MOTIVO], float(vence))
        self.conexion = conexion

    def _guardar(self, clave, hora, motivo, vence, olvidadas):
        if self.conexion is None:
            return
        try:
            with self.conexion:   # una transacción: se guarda todo o nada
                for ip, ua in olvidadas:
                    self.conexion.execute("DELETE FROM marcas WHERE ip = ? AND ua = ?", (ip, ua))
                self.conexion.execute(
                    "INSERT INTO marcas (ip, ua, hora, vence, motivo) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT (ip, ua) DO UPDATE SET vence = excluded.vence",
                    (*clave, hora, vence, motivo),
                )
        except sqlite3.Error as error:
            _aviso(f"no se pudo guardar la marca en {self.archivo}: {error}")

    # --- Como un set() de (ip, ua) ----------------------------------------------

    def _vigente(self, clave):
        """True si la clave está marcada y no venció (si venció, se olvida). Con el candado tomado."""
        marca = self.marcas.get(clave)
        if marca is None:
            return False
        if marca[2] > self.reloj():
            return True
        del self.marcas[clave]
        return False

    def __contains__(self, clave):
        clave = clave_de(clave)
        with self.candado:
            return self._vigente(clave)

    def __len__(self):
        with self.candado:
            ahora = self.reloj()
            return sum(1 for _h, _m, vence in self.marcas.values() if vence > ahora)

    def __iter__(self):
        with self.candado:
            ahora = self.reloj()
            return iter([c for c, (_h, _m, vence) in self.marcas.items() if vence > ahora])

    def marcado(self, ip, ua):
        return (ip, ua) in self

    def add(self, clave, motivo=""):
        """Marca (ip, ua). Si ya estaba vigente, solo renueva el vencimiento (mismo motivo y hora).
        motivo: texto o lista de etiquetas."""
        if not isinstance(motivo, str):
            motivo = ", ".join(motivo)
        clave, motivo = clave_de(clave), motivo[:MAX_MOTIVO]
        with self.candado:
            vence = self.reloj() + self.segundos
            if self._vigente(clave):
                hora, motivo, _ = self.marcas[clave]
                self.marcas[clave] = (hora, motivo, vence)
                self._guardar(clave, hora, motivo, vence, [])
                return
            olvidadas = []
            while len(self.marcas) >= self.limite:
                olvidadas.append(self.marcas.popitem(last=False)[0])
            hora = _ahora()
            self.marcas[clave] = (hora, motivo, vence)
            self._guardar(clave, hora, motivo, vence, olvidadas)

    def marcar(self, ip, ua, motivo=""):
        self.add((ip, ua), motivo)

    # --- Para el panel ----------------------------------------------------------

    def lista(self):
        """[{ip, ua, hora, motivo, vence}, ...] vigentes, de la más vieja a la más nueva."""
        with self.candado:
            ahora = self.reloj()
            return [{"ip": ip, "ua": ua, "hora": hora, "motivo": motivo, "vence": vence}
                    for (ip, ua), (hora, motivo, vence) in self.marcas.items() if vence > ahora]

    def cerrar(self):
        with self.candado:
            if self.conexion is not None:
                self.conexion.close()
                self.conexion = None


def leer_archivo(archivo, ahora=None):
    """Lee las marcas de un archivo de memoria SIN modificarlo (para el panel).

    Devuelve [{ip, ua, hora, motivo}, ...] vigentes, de la más vieja a la más nueva, o None
    si el archivo no existe o no se puede leer. Un archivo viejo (solo la tabla "marcadas",
    por IP) se lee igual, con ua vacío.
    """
    if not archivo or not os.path.exists(archivo):
        return None
    ahora = time.time() if ahora is None else ahora
    try:
        uri = "file:" + os.path.abspath(archivo).replace("?", "%3f").replace("#", "%23") + "?mode=ro"
        conexion = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            tablas = {fila[0] for fila in conexion.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "marcas" in tablas:
                filas = conexion.execute(
                    "SELECT ip, ua, hora, motivo FROM marcas WHERE vence > ? ORDER BY orden", (ahora,)
                ).fetchall()
            else:
                filas = conexion.execute("SELECT ip, '', hora, motivo FROM marcadas ORDER BY orden").fetchall()
        finally:
            conexion.close()
    except sqlite3.Error:
        return None
    return [{"ip": str(ip), "ua": str(ua or ""), "hora": str(hora or ""), "motivo": str(motivo or "")}
            for ip, ua, hora, motivo in filas]
