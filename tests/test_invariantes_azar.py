"""Prueba "con estados al azar": varios usuarios hacen acciones al azar y, después de
CADA acción, se revisa que la tienda no haya quedado en un estado imposible.

Con semillas fijas (se repite igual siempre), 4 usuarios hacen 60 acciones al azar
cada uno, mezcladas: registrarse, entrar/salir, agregar al carrito cantidades raras
(negativas, 0, enormes, texto), cupones (BIENVENIDA10 e inventados), checkout con y
sin dirección, pago simulado, cancelar, mirar pedidos ajenos y reseñas.

Después de cada acción se revisa:
- ninguna respuesta es un error 500;
- todos los oráculos de tienda/oraculos.py (stock nunca negativo, stock + unidades en
  pedidos no cancelados = stock inicial, total = suma(precio*cantidad) - descuento,
  ningún pedido pagado sin dirección, cupón usado como mucho 1 vez por usuario, ...);
- un usuario nunca ve ni toca un pedido ajeno (403/404, o al login si no entró) y el
  pedido ajeno no cambia;
- la dirección de un usuario nunca aparece en las páginas de otro (ClienteVigilado).

Si falla, el mensaje trae la semilla y los últimos pasos para repetirlo.
"""

import os
import random
import sqlite3

import pytest

from tienda import oraculos

from conftest import CLAVE, ClienteVigilado

# Por defecto 5 semillas (~1200 acciones, menos de 20 s). Para la corrida larga:
#   AZAR_SEMILLAS=20 pytest tests/test_invariantes_azar.py
SEMILLAS = range(int(os.environ.get("AZAR_SEMILLAS", "5")))
USUARIOS = 4
ACCIONES_POR_USUARIO = 60

CANTIDADES_RARAS = ["1", "1", "1", "2", "2", "3", "0", "-1", "-5", "20", "21", "999999", "99999999999999999999",
                    "abc", "1.5", "1e3", " 2", "", "0x10"]
CUPONES = ["BIENVENIDA10", "BIENVENIDA10", "bienvenida10", "BIENVENIDA100", "GRATIS",
           "' OR 1=1 --", "", "BIENVENIDA10 "]
RESENAS = ["Muy bueno", "", "x" * 5000, "linea 1\nlinea 2", "nulo\x00aca", "<script>alert(1)</script>"]


class Recorrido:
    """Estado de una corrida con una semilla: usuarios, pasos hechos y referencia de stock."""

    def __init__(self, app, semilla):
        self.app = app
        self.semilla = semilla
        self.azar = random.Random(semilla)
        self.ruta_db = app.config["DATABASE"]
        self.pasos = []
        with self.leer() as db:
            self.foto = oraculos.foto_stock(db)
            self.productos = [f["id"] for f in db.execute("SELECT id FROM productos")]
        self.usuarios = []
        for i in range(USUARIOS):
            cliente = app.test_client()
            # Cada usuario desde su propia IP (los topes por IP no se mezclan entre usuarios).
            cliente.environ_base["REMOTE_ADDR"] = f"10.9.{semilla}.{i + 1}"
            direccion = f"Direccion-unica-{semilla}-{i}"
            self.usuarios.append(
                {"n": i, "cliente": cliente, "email": f"azar{i}@s{semilla}.test", "registrado": False,
                 "direccion": direccion}
            )
        # Oráculo de dueño: la dirección de cada uno nunca aparece en las páginas de otro.
        for u in self.usuarios:
            u["cliente"].prohibidos = tuple(o["direccion"] for o in self.usuarios if o is not u)

    def leer(self):
        conexion = sqlite3.connect(f"file:{self.ruta_db}?mode=ro", uri=True)
        conexion.row_factory = sqlite3.Row
        return conexion

    def consultar(self, sql, parametros=()):
        with self.leer() as db:
            return [dict(f) for f in db.execute(sql, parametros).fetchall()]

    def fallar(self, motivo):
        pytest.fail(
            f"semilla {self.semilla}: {motivo}\nÚltimos pasos:\n  " + "\n  ".join(self.pasos[-15:]),
            pytrace=False,
        )

    # --- Peticiones ---------------------------------------------------------

    def _csrf(self, cliente):
        with cliente.session_transaction() as sesion:
            if "csrf" not in sesion:
                sesion["csrf"] = f"csrf-azar-{self.azar.random()}"
            return sesion["csrf"]

    def pedir(self, u, metodo, ruta, datos=None):
        cliente = u["cliente"]
        if metodo == "GET":
            respuesta = cliente.get(ruta)
        else:
            datos = dict(datos or {})
            datos["csrf"] = self._csrf(cliente)
            respuesta = cliente.post(ruta, data=datos)
        self.pasos.append(f"usuario {u['n']}: {metodo} {ruta} {datos or ''} -> {respuesta.status_code}")
        if respuesta.status_code >= 500:
            self.fallar(f"error {respuesta.status_code} en {metodo} {ruta}")
        return respuesta

    def _usuario_id(self, u):
        filas = self.consultar("SELECT id FROM usuarios WHERE email = ?", (u["email"],))
        return filas[0]["id"] if filas else None

    def _pedidos(self, usuario_id=None, ajenos=False, estado=None):
        sql, parametros = "SELECT id, usuario_id, estado FROM pedidos WHERE 1 = 1", []
        if usuario_id is not None:
            sql += " AND usuario_id != ?" if ajenos else " AND usuario_id = ?"
            parametros.append(usuario_id)
        if estado:
            sql += " AND estado = ?"
            parametros.append(estado)
        return self.consultar(sql, parametros)

    # --- Acciones -------------------------------------------------------------

    def registrarse(self, u):
        self.pedir(u, "POST", "/registro", {"email": u["email"], "clave": CLAVE, "nombre": f"Azar {u['n']}"})
        if self._usuario_id(u) is not None:
            u["registrado"] = True

    def entrar(self, u):
        clave = CLAVE if self.azar.random() < 0.85 else "clave-equivocada"
        self.pedir(u, "POST", "/login", {"email": u["email"], "clave": clave})

    def salir(self, u):
        self.pedir(u, "POST", "/logout")

    def agregar(self, u):
        producto = self.azar.choice(self.productos + [0, 9999, "x"])
        self.pedir(u, "POST", "/carrito/agregar", {"producto_id": producto, "cantidad": self.azar.choice(CANTIDADES_RARAS)})

    def actualizar(self, u):
        producto = self.azar.choice(self.productos)
        self.pedir(u, "POST", f"/carrito/actualizar/{producto}", {"cantidad": self.azar.choice(CANTIDADES_RARAS)})

    def quitar(self, u):
        self.pedir(u, "POST", f"/carrito/quitar/{self.azar.choice(self.productos)}")

    def cupon(self, u):
        if self.azar.random() < 0.2:
            self.pedir(u, "POST", "/carrito/cupon/quitar")
        else:
            self.pedir(u, "POST", "/carrito/cupon", {"codigo": self.azar.choice(CUPONES)})

    def direccion(self, u):
        valor = u["direccion"] if self.azar.random() < 0.8 else ""
        self.pedir(u, "POST", "/perfil/", {"nombre": f"Azar {u['n']}", "direccion": valor})

    def checkout(self, u):
        self.pedir(u, "POST", "/pedidos/checkout")

    def _pedido_propio_o_cualquiera(self, u):
        propios = self._pedidos(self._usuario_id(u)) if u["registrado"] else []
        if propios and self.azar.random() < 0.8:
            return self.azar.choice(propios)["id"]
        return self.azar.randint(1, 30)

    def pagar(self, u):
        self.pedir(u, "POST", f"/pedidos/{self._pedido_propio_o_cualquiera(u)}/pagar-simulado")

    def cancelar(self, u):
        self.pedir(u, "POST", f"/pedidos/{self._pedido_propio_o_cualquiera(u)}/cancelar")

    def ver_propios(self, u):
        self.pedir(u, "GET", self.azar.choice(["/pedidos/", "/carrito/", "/perfil/", "/"]))
        pedido = self._pedido_propio_o_cualquiera(u)
        self.pedir(u, "GET", f"/pedidos/{pedido}")

    def ver_ajeno(self, u):
        """Mirar, pagar o cancelar un pedido ajeno: nunca se puede, y el pedido no cambia."""
        usuario_id = self._usuario_id(u)
        ajenos = self._pedidos(usuario_id, ajenos=True) if usuario_id else self._pedidos()
        if not ajenos:
            return
        pedido = self.azar.choice(ajenos)
        antes = self.consultar("SELECT * FROM pedidos WHERE id = ?", (pedido["id"],))
        metodo, ruta = self.azar.choice([
            ("GET", f"/pedidos/{pedido['id']}"),
            ("GET", f"/pedidos/{pedido['id']}/pagar"),
            ("POST", f"/pedidos/{pedido['id']}/pagar-simulado"),
            ("POST", f"/pedidos/{pedido['id']}/cancelar"),
        ])
        r = self.pedir(u, metodo, ruta)
        dentro = self.esta_dentro(u)
        permitidos = (403, 404) if dentro else (302, 403, 404)
        if r.status_code not in permitidos:
            self.fallar(f"usuario {u['n']} pidió el pedido ajeno {pedido['id']} y recibió {r.status_code}")
        if r.status_code == 302 and "/login" not in r.headers.get("Location", ""):
            self.fallar(f"usuario {u['n']} sin sesión fue mandado a {r.headers.get('Location')} con un pedido ajeno")
        if self.consultar("SELECT * FROM pedidos WHERE id = ?", (pedido["id"],)) != antes:
            self.fallar(f"usuario {u['n']} cambió el pedido ajeno {pedido['id']} con {metodo} {ruta}")

    def resena(self, u):
        self.pedir(u, "POST", f"/resenas/{self.azar.choice(self.productos + [9999])}", {"texto": self.azar.choice(RESENAS)})

    def esta_dentro(self, u):
        with u["cliente"].session_transaction() as sesion:
            return bool(sesion.get("usuario_id"))

    # --- Invariantes ------------------------------------------------------------

    def revisar(self):
        with self.leer() as db:
            violaciones = oraculos.revisar(db, foto=self.foto)
        if violaciones:
            self.fallar("estado imposible: " + "; ".join(str(v) for v in violaciones))

    def correr(self):
        acciones = [
            (self.registrarse, 1), (self.entrar, 1), (self.salir, 1), (self.agregar, 8), (self.actualizar, 2),
            (self.quitar, 1), (self.cupon, 3), (self.direccion, 3), (self.checkout, 5), (self.pagar, 3),
            (self.cancelar, 2), (self.ver_propios, 2), (self.ver_ajeno, 3), (self.resena, 1),
        ]
        funciones = [f for f, _ in acciones]
        pesos = [p for _, p in acciones]
        turnos = [u for u in self.usuarios for _ in range(ACCIONES_POR_USUARIO)]
        self.azar.shuffle(turnos)
        for u in turnos:
            if not u["registrado"]:
                accion = self.registrarse
            elif not self.esta_dentro(u) and self.azar.random() < 0.7:
                accion = self.entrar
            else:
                accion = self.azar.choices(funciones, pesos)[0]
            accion(u)
            self.revisar()
        return len(turnos)


@pytest.fixture
def app_rapida(tmp_path, monkeypatch):
    """La misma tienda de prueba (ver conftest.app), pero rápida: la base va en memoria
    compartida si existe (/dev/shm) y el cifrado de claves es barato."""
    import shutil
    import tempfile

    from werkzeug.security import generate_password_hash

    from tienda import auth, create_app, seguridad

    carpeta = tempfile.mkdtemp(dir="/dev/shm") if os.path.isdir("/dev/shm") else str(tmp_path)
    monkeypatch.setenv("DATABASE", os.path.join(carpeta, "azar.db"))
    monkeypatch.setenv("SECRET_KEY", "clave-secreta-solo-para-pruebas-0123456789")
    monkeypatch.setenv("PAGO_SECRETO", "secreto-pasarela-solo-para-pruebas-987654")
    monkeypatch.setenv("PAGO_SIMULADO", "1")
    monkeypatch.delenv("PROXIES", raising=False)
    monkeypatch.delenv("COOKIE_SEGURA", raising=False)
    monkeypatch.setattr(auth, "generate_password_hash", lambda clave: generate_password_hash(clave, "pbkdf2:sha256:1000"))
    seguridad._intentos.clear()
    aplicacion = create_app()
    aplicacion.testing = True
    aplicacion.test_client_class = ClienteVigilado
    yield aplicacion
    seguridad._intentos.clear()
    if carpeta != str(tmp_path):
        shutil.rmtree(carpeta, ignore_errors=True)


@pytest.mark.parametrize("semilla", SEMILLAS)
def test_invariantes_con_acciones_al_azar(app_rapida, semilla):
    recorrido = Recorrido(app_rapida, semilla)
    hechas = recorrido.correr()
    assert hechas == USUARIOS * ACCIONES_POR_USUARIO
    # La corrida tiene que haber llegado a estados interesantes (si no, no prueba nada).
    estados = {f["estado"] for f in recorrido.consultar("SELECT estado FROM pedidos")}
    assert "pendiente" in estados or "pagada" in estados or "cancelada" in estados, "no se creó ningún pedido"
