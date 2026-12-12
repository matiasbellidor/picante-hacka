"""Piezas comunes de las pruebas de seguridad y de "usuario normal".

Ideas (ver GUIA_PRUEBAS.md, sección 1):
- Oráculo de fuga: TODA respuesta se revisa; no puede traer contraseñas cifradas,
  secretos ni errores internos.
- Oráculo de dueño: cada usuario de prueba tiene un dato único plantado (su
  dirección). Si el dato de A aparece en una respuesta para B, hay fuga.
"""

import re

import pytest
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

CLAVE = "clave-de-prueba-123"
DIRECCION_A = "Calle A 111"
DIRECCION_B = "Calle B 222"

# Textos que nunca pueden aparecer en una respuesta de la tienda.
PROHIBIDOS_SIEMPRE = ["password_hash", "$2b$", "scrypt:", "pbkdf2:", "Traceback"]

TOKEN_CSRF = re.compile(r'name="csrf" value="([^"]+)"')
ID_PEDIDO = re.compile(r"/pedidos/(\d+)/pagar")


class ClienteVigilado(FlaskClient):
    """Cliente de pruebas que revisa cada respuesta con los oráculos de fuga y de dueño."""

    prohibidos = ()

    def open(self, *args, **kwargs):
        respuesta = super().open(*args, **kwargs)
        tipo = respuesta.headers.get("Content-Type", "")
        if tipo.startswith(("text/", "application/json")):
            cuerpo = respuesta.get_data(as_text=True)
            app = self.application
            secretos = [app.config["SECRET_KEY"], app.config["PAGO_SECRETO"]]
            for texto in PROHIBIDOS_SIEMPRE + secretos + list(self.prohibidos):
                assert texto not in cuerpo, f"FUGA: la respuesta trae {texto!r} ({respuesta.request.path})"
        return respuesta


# --- La app ---------------------------------------------------------------------

@pytest.fixture
def app(tmp_path, monkeypatch):
    """Una tienda nueva por prueba, con la base en un archivo temporal."""
    monkeypatch.setenv("DATABASE", str(tmp_path / "prueba.db"))
    monkeypatch.setenv("SECRET_KEY", "clave-secreta-solo-para-pruebas-0123456789")
    monkeypatch.setenv("PAGO_SECRETO", "secreto-pasarela-solo-para-pruebas-987654")
    # Las pruebas usan la pasarela simulada (en producción está apagada por defecto).
    monkeypatch.setenv("PAGO_SIMULADO", "1")
    monkeypatch.delenv("PROXIES", raising=False)
    monkeypatch.delenv("COOKIE_SEGURA", raising=False)

    from tienda import create_app, seguridad

    # El contador de intentos fallidos vive en memoria del módulo: se limpia
    # para que una prueba no herede bloqueos de otra.
    seguridad._intentos.clear()

    aplicacion = create_app()
    aplicacion.testing = True
    aplicacion.test_client_class = ClienteVigilado
    yield aplicacion
    seguridad._intentos.clear()


def consultar(app, sql, parametros=()):
    """Lee la base directo (para verificar el estado real, no lo que dice la página)."""
    from tienda.db import get_db

    with app.app_context():
        return [dict(fila) for fila in get_db().execute(sql, parametros).fetchall()]


def ejecutar(app, sql, parametros=()):
    from tienda.db import get_db

    with app.app_context():
        db = get_db()
        cursor = db.execute(sql, parametros)
        db.commit()
        return cursor.lastrowid


# --- Ayudas para navegar ------------------------------------------------------------

def token(cliente, ruta="/login"):
    """Token CSRF de la sesión, sacado de una página con formulario."""
    html = cliente.get(ruta).get_data(as_text=True)
    encontrado = TOKEN_CSRF.search(html)
    if encontrado:
        return encontrado.group(1)
    with cliente.session_transaction() as sesion:
        return sesion.get("csrf", "")


def post(cliente, ruta, datos=None, **kwargs):
    """POST con el token CSRF válido de la sesión."""
    datos = dict(datos or {})
    datos.setdefault("csrf", token(cliente))
    return cliente.post(ruta, data=datos, **kwargs)


def registrar(cliente, email, clave=CLAVE, nombre="Cliente de prueba"):
    return post(cliente, "/registro", {"email": email, "clave": clave, "nombre": nombre})


def login(cliente, email, clave=CLAVE, siguiente=None):
    ruta = "/login" + (f"?siguiente={siguiente}" if siguiente else "")
    return cliente.post(ruta, data={"email": email, "clave": clave, "csrf": token(cliente)})


def logout(cliente):
    return post(cliente, "/logout")


def logueado(cliente):
    """True si la sesión está iniciada (el carrito no redirige al login)."""
    return cliente.get("/carrito/").status_code == 200


def guardar_direccion(cliente, direccion, nombre="Cliente de prueba"):
    return post(cliente, "/perfil/", {"nombre": nombre, "direccion": direccion})


def crear_admin(app, email="admin@tienda.test", clave="clave-admin-larga-123"):
    ejecutar(
        app,
        "INSERT INTO usuarios (email, password_hash, rol) VALUES (?, ?, 'admin')",
        (email, generate_password_hash(clave)),
    )
    return email, clave


def productos_con_stock(app, minimo=2):
    return consultar(
        app,
        "SELECT id, nombre, precio_centavos, stock FROM productos WHERE activo = 1 AND stock >= ? ORDER BY id",
        (minimo,),
    )


def agregar(cliente, producto_id, cantidad=1, **extra):
    return post(cliente, "/carrito/agregar", {"producto_id": producto_id, "cantidad": cantidad, **extra})


def aplicar_cupon(cliente, codigo):
    return post(cliente, "/carrito/cupon", {"codigo": codigo})


def checkout(cliente, **extra):
    """Finaliza la compra. Devuelve el id del pedido creado, o None si no se creó."""
    respuesta = post(cliente, "/pedidos/checkout", extra)
    encontrado = ID_PEDIDO.search(respuesta.headers.get("Location", ""))
    return int(encontrado.group(1)) if encontrado else None


def pagar_simulado(cliente, pedido_id):
    return post(cliente, f"/pedidos/{pedido_id}/pagar-simulado")


def comprar(cliente, app, cantidad_productos=1):
    """Arma un carrito y crea un pedido pendiente. Devuelve su id."""
    for producto in productos_con_stock(app)[:cantidad_productos]:
        agregar(cliente, producto["id"], 1)
    pedido_id = checkout(cliente)
    assert pedido_id is not None, "no se pudo crear el pedido de prueba"
    return pedido_id


def comprar_y_pagar(cliente, app, producto_id):
    """Compra y paga el producto (regla: solo reseña quien tiene un pedido PAGADO con él)."""
    agregar(cliente, producto_id, 1)
    pedido_id = checkout(cliente)
    assert pedido_id is not None, "no se pudo crear el pedido de prueba"
    pagar_simulado(cliente, pedido_id)
    assert estado_pedido(app, pedido_id) == "pagada", "no se pudo pagar el pedido de prueba"
    return pedido_id


def estado_pedido(app, pedido_id):
    return consultar(app, "SELECT estado FROM pedidos WHERE id = ?", (pedido_id,))[0]["estado"]


# --- Clientes: anónimo, A, B y admin ------------------------------------------------

@pytest.fixture
def anon(app):
    return app.test_client()


def _cliente_con_dato(app, email, direccion, ajeno):
    cliente = app.test_client()
    registrar(cliente, email)
    guardar_direccion(cliente, direccion)
    assert logueado(cliente), f"no se pudo registrar {email}"
    # Oráculo de dueño: el dato del otro usuario nunca puede aparecer acá.
    cliente.prohibidos = (ajeno,)
    return cliente


@pytest.fixture
def cliente_a(app):
    return _cliente_con_dato(app, "a@prueba.test", DIRECCION_A, DIRECCION_B)


@pytest.fixture
def cliente_b(app):
    return _cliente_con_dato(app, "b@prueba.test", DIRECCION_B, DIRECCION_A)


@pytest.fixture
def admin(app):
    email, clave = crear_admin(app)
    cliente = app.test_client()
    login(cliente, email, clave)
    assert logueado(cliente), "no se pudo entrar como admin"
    return cliente
