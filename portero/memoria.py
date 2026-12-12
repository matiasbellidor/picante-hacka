"""Memoria del portero: las IPs marcadas sobreviven a un reinicio.

Sin esto, al reiniciar el portero se olvidan los atacantes y vuelven a entrar a la
tienda real hasta que ataquen de nuevo. Con PORTERO_MEMORIA apuntando a un archivo,
cada IP marcada se guarda ahí (SQLite, biblioteca estándar) y se carga al arrancar.

Se comporta como el set() que usaba portero.py (ip in memoria, len(memoria),
memoria.add(ip)), así el cambio en portero.py es mínimo.

Cuidados:
- Escritura segura entre threads: un candado propio y una sola conexión.
- Límite de tamaño (50.000 IPs por defecto): al pasarse, se olvidan las más viejas.
- Si el archivo no se puede abrir o escribir, se avisa por stderr y el portero sigue
  funcionando con la memoria en RAM (nunca se cae por esto).
- El archivo se crea con permisos 0o600 (solo el usuario que corre el portero).

Variables de entorno:
    PORTERO_MEMORIA       archivo SQLite de IPs marcadas. Vacío o sin definir = solo en RAM
                          (levantar.sh usa portero/marcadas.db).
    PORTERO_MEMORIA_MAX   cuántas IPs recordar como máximo (por defecto 50.000)
"""

import os
import sqlite3
import sys
import threading
from collections import OrderedDict
from datetime import datetime, timezone

LIMITE_POR_DEFECTO = 50_000
MAX_IP = 45          # igual que portero.ip_de
MAX_MOTIVO = 200

ESQUEMA = """
CREATE TABLE IF NOT EXISTS marcadas (
    orden  INTEGER PRIMARY KEY AUTOINCREMENT,
    ip     TEXT NOT NULL UNIQUE,
    hora   TEXT NOT NULL,
    motivo TEXT NOT NULL DEFAULT ''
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


class Memoria:
    """IPs marcadas, en orden de llegada (la primera es la más vieja)."""

    def __init__(self, archivo=None, limite=None):
        self.archivo = archivo or None
        self.limite = max(1, int(limite)) if limite else _limite_de_entorno()
        self.candado = threading.RLock()
        self.ips = OrderedDict()   # ip -> (hora, motivo)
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
            filas = conexion.execute(
                "SELECT ip, hora, motivo FROM marcadas ORDER BY orden DESC LIMIT ?", (self.limite,)
            ).fetchall()
            # Si el archivo tenía más que el límite (bajaron PORTERO_MEMORIA_MAX), se recorta.
            conexion.execute(
                "DELETE FROM marcadas WHERE orden NOT IN (SELECT orden FROM marcadas ORDER BY orden DESC LIMIT ?)",
                (self.limite,),
            )
            conexion.commit()
        except (OSError, sqlite3.Error) as error:
            _aviso(f"no se pudo usar la memoria {self.archivo} ({error}); las IPs marcadas quedan solo en RAM")
            self.archivo = None
            return
        for ip, hora, motivo in reversed(filas):
            if isinstance(ip, str) and ip:
                self.ips[ip[:MAX_IP]] = (str(hora or ""), str(motivo or "")[:MAX_MOTIVO])
        self.conexion = conexion

    def _guardar(self, ip, hora, motivo, olvidadas):
        if self.conexion is None:
            return
        try:
            with self.conexion:   # una transacción: se guarda todo o nada
                for vieja in olvidadas:
                    self.conexion.execute("DELETE FROM marcadas WHERE ip = ?", (vieja,))
                self.conexion.execute(
                    "INSERT OR IGNORE INTO marcadas (ip, hora, motivo) VALUES (?, ?, ?)", (ip, hora, motivo)
                )
        except sqlite3.Error as error:
            _aviso(f"no se pudo guardar la IP marcada en {self.archivo}: {error}")

    # --- Como un set() --------------------------------------------------------

    def __contains__(self, ip):
        with self.candado:
            return ip in self.ips

    def __len__(self):
        with self.candado:
            return len(self.ips)

    def __iter__(self):
        with self.candado:
            return iter(list(self.ips))

    def add(self, ip, motivo=""):
        """Marca la IP (si ya estaba, no cambia nada). motivo: texto o lista de etiquetas."""
        if not isinstance(motivo, str):
            motivo = ", ".join(motivo)
        ip, motivo = str(ip)[:MAX_IP], motivo[:MAX_MOTIVO]
        with self.candado:
            if ip in self.ips:
                return
            olvidadas = []
            while len(self.ips) >= self.limite:
                olvidadas.append(self.ips.popitem(last=False)[0])
            hora = _ahora()
            self.ips[ip] = (hora, motivo)
            self._guardar(ip, hora, motivo, olvidadas)

    # --- Para el panel ----------------------------------------------------------

    def lista(self):
        """[{ip, hora, motivo}, ...] de la más vieja a la más nueva."""
        with self.candado:
            return [{"ip": ip, "hora": hora, "motivo": motivo} for ip, (hora, motivo) in self.ips.items()]

    def cerrar(self):
        with self.candado:
            if self.conexion is not None:
                self.conexion.close()
                self.conexion = None


def leer_archivo(archivo):
    """Lee las IPs marcadas de un archivo de memoria SIN modificarlo (para el panel).

    Devuelve [{ip, hora, motivo}, ...] de la más vieja a la más nueva, o None si el
    archivo no existe o no se puede leer.
    """
    if not archivo or not os.path.exists(archivo):
        return None
    try:
        uri = "file:" + os.path.abspath(archivo).replace("?", "%3f").replace("#", "%23") + "?mode=ro"
        conexion = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            filas = conexion.execute("SELECT ip, hora, motivo FROM marcadas ORDER BY orden").fetchall()
        finally:
            conexion.close()
    except sqlite3.Error:
        return None
    return [{"ip": str(ip), "hora": str(hora or ""), "motivo": str(motivo or "")} for ip, hora, motivo in filas]
