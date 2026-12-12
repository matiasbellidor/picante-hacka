"""Pruebas de propiedades con los oráculos (tienda/oraculos.py).

Idea: muchos usuarios hacen cientos de acciones al azar (legítimas y de ataque),
algunas en paralelo con threads para provocar carreras. Después de cada ronda,
los oráculos revisan la base: tiene que haber 0 violaciones, pase lo que pase.

Todo con `random` y semilla fija: si algo falla, se repite igual.
"""

import hashlib
import hmac
import json
import random
import threading

import pytest
from werkzeug.security import generate_password_hash

from conftest import CLAVE, consultar, ejecutar, login, post
from tienda import oraculos
from tienda.db import get_db


# --- Ayudas -----------------------------------------------------------------------

def revisar(app, foto=None, con_registro=True):
    """Corre todos los oráculos sobre la base de la app de prueba."""
    with app.app_context():
        entradas = oraculos._leer_registro(app.extensions["registro"]["archivo"]) if con_registro else None
        return oraculos.revisar(get_db(), foto=foto, entradas=entradas)


def foto(app):
    with app.app_context():
        return oraculos.foto_stock(get_db())


def aviso(app, cuerpo, firma=None):
    """Aviso de pago a la pasarela. Sin firma dada: se firma con el secreto real."""
    if firma is None:
        firma = hmac.new(app.config["PAGO_SECRETO"].encode(), cuerpo, hashlib.sha256).hexdigest()
    return app.test_client().post(
        "/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firma, "Content-Type": "application/json"}
    )


def marcas(i):
    return f"NOMBRE-UNICO-{i}-q7z", f"DIRECCION-UNICA-{i}-k3w"


def crear_clientes(app, cantidad):
    """Usuarios con datos marcados únicos. Cada cliente tiene prohibidas las marcas de los demás."""
    clientes = []
    for i in range(cantidad):
        nombre, direccion = marcas(i)
        ejecutar(
            app,
            "INSERT INTO usuarios (email, password_hash, nombre, direccion) VALUES (?, ?, ?, ?)",
            (f"u{i}@prop.test", generate_password_hash(CLAVE), nombre, direccion),
        )
        cliente = app.test_client()
        login(cliente, f"u{i}@prop.test")
        assert cliente.get("/carrito/").status_code == 200
        cliente.prohibidos = tuple(m for j in range(cantidad) if j != i for m in marcas(j))
        cliente.indice = i
        clientes.append(cliente)
    return clientes


@pytest.fixture
def app_aislada(app, tmp_path):
    """La app de prueba con su propio registro de peticiones (para el oráculo de pagos)."""
    app.extensions["registro"]["archivo"] = str(tmp_path / "registro.jsonl")
    return app


# --- Acciones al azar ---------------------------------------------------------------

CANTIDADES = ["1", "2", "3", "5", "20", "21", "0", "-1", "-20", "10" * 15, "1e3", "abc", "", " 2 "]
CUPONES = ["BIENVENIDA10", "bienvenida10", " BIENVENIDA10 ", "INVENTADO", "' OR 1=1--", "B" * 100]


def _uid(app, cliente):
    return consultar(app, "SELECT id FROM usuarios WHERE email = ?", (f"u{cliente.indice}@prop.test",))[0]["id"]


def accion_al_azar(app, cliente, azar, errores):
    """Hace UNA acción al azar. Anota en `errores` cualquier respuesta 500 o fuga de pedido ajeno."""
    pedidos = consultar(app, "SELECT id, usuario_id, total, estado FROM pedidos")
    uid = _uid(app, cliente)
    propios = [p for p in pedidos if p["usuario_id"] == uid]
    ajenos = [p for p in pedidos if p["usuario_id"] != uid]
    cualquier_id = azar.choice([p["id"] for p in pedidos] + [0, -1, 999999, 10 ** 25])
    producto = azar.randint(-1, 12)
    tipo = azar.choices(
        [
            "agregar", "actualizar", "quitar", "cupon", "quitar_cupon", "checkout", "cancelar",
            "pagar_simulado", "aviso_firmado", "aviso_falso", "aviso_monto_malo", "ver_ajeno",
            "cancelar_ajeno", "pagar_ajeno", "perfil", "paginas",
        ],
        weights=[14, 6, 3, 5, 2, 10, 5, 5, 4, 3, 3, 3, 3, 3, 2, 3],
    )[0]

    if tipo == "agregar":
        r = post(cliente, "/carrito/agregar", {"producto_id": producto, "cantidad": azar.choice(CANTIDADES),
                                              "precio_centavos": "1", "precio": "1"})
    elif tipo == "actualizar":
        r = post(cliente, f"/carrito/actualizar/{max(producto, 0)}", {"cantidad": azar.choice(CANTIDADES)})
    elif tipo == "quitar":
        r = post(cliente, f"/carrito/quitar/{max(producto, 0)}")
    elif tipo == "cupon":
        r = post(cliente, "/carrito/cupon", {"codigo": azar.choice(CUPONES)})
    elif tipo == "quitar_cupon":
        r = post(cliente, "/carrito/cupon/quitar")
    elif tipo == "checkout":
        # Intentos de mandar el total o el descuento desde el navegador: se ignoran.
        r = post(cliente, "/pedidos/checkout", {"total": "1", "descuento": "999999999", "cupon_id": "1"})
    elif tipo == "cancelar":
        destino = azar.choice(propios)["id"] if propios else cualquier_id
        r = post(cliente, f"/pedidos/{destino}/cancelar")
    elif tipo == "pagar_simulado":
        destino = azar.choice(propios)["id"] if propios else cualquier_id
        r = post(cliente, f"/pedidos/{destino}/pagar-simulado")
    elif tipo == "aviso_firmado":
        # Aviso bien firmado (como la pasarela real), a veces repetido o para un pedido ajeno.
        p = azar.choice(pedidos) if pedidos else {"id": cualquier_id, "total": 1}
        cuerpo = json.dumps({"pedido_id": p["id"], "monto": p["total"], "estado": azar.choice(["aprobado", "rechazado"])})
        r = aviso(app, cuerpo.encode())
    elif tipo == "aviso_falso":
        p = azar.choice(pedidos) if pedidos else {"id": cualquier_id, "total": 1}
        cuerpo = json.dumps({"pedido_id": p["id"], "monto": p["total"], "estado": "aprobado"}).encode()
        r = aviso(app, cuerpo, firma=azar.choice(["", "0" * 64, hashlib.sha256(cuerpo).hexdigest()]))
        if r.status_code != 400:
            errores.append(f"aviso con firma falsa aceptado: {r.status_code}")
    elif tipo == "aviso_monto_malo":
        p = azar.choice(pedidos) if pedidos else {"id": cualquier_id, "total": 1}
        monto = azar.choice([1, 0, -5, p["total"] - 1, p["total"] + 1, "1e9", None])
        r = aviso(app, json.dumps({"pedido_id": p["id"], "monto": monto, "estado": "aprobado"}).encode())
        if r.status_code != 400:
            errores.append(f"aviso con monto {monto!r} aceptado para el pedido {p['id']}")
    elif tipo in ("ver_ajeno", "cancelar_ajeno", "pagar_ajeno"):
        if not ajenos:
            return
        destino = azar.choice(ajenos)
        if tipo == "ver_ajeno":
            ruta = azar.choice([f"/pedidos/{destino['id']}", f"/pedidos/{destino['id']}/pagar"])
            r = cliente.get(ruta)
        else:
            ruta = f"/pedidos/{destino['id']}/" + ("cancelar" if tipo == "cancelar_ajeno" else "pagar-simulado")
            r = post(cliente, ruta)
        if r.status_code != 404:
            errores.append(f"{ruta} de otro usuario respondió {r.status_code}")
    elif tipo == "perfil":
        nombre, direccion = marcas(cliente.indice)
        r = post(cliente, "/perfil/", {"nombre": nombre, "direccion": azar.choice([direccion, "", " "]),
                                       "rol": "admin", "role": "admin", "usuario_id": "1"})
    else:
        r = cliente.get(azar.choice(["/pedidos/", "/carrito/", "/perfil/", "/", "/productos/1"]))

    if r.status_code >= 500:
        errores.append(f"{tipo}: error {r.status_code}")


def ronda(app, clientes, azar, acciones, en_paralelo):
    """Cada cliente hace `acciones` acciones; en paralelo, un thread por cliente."""
    errores = []
    semillas = [azar.randrange(10 ** 9) for _ in clientes]

    def trabajar(cliente, semilla):
        propio = random.Random(semilla)
        try:
            for _ in range(acciones):
                accion_al_azar(app, cliente, propio, errores)
        except Exception as error:  # noqa: BLE001 - se informa abajo
            errores.append(f"excepción en cliente {cliente.indice}: {error!r}")

    if en_paralelo:
        hilos = [threading.Thread(target=trabajar, args=(c, s)) for c, s in zip(clientes, semillas)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
    else:
        for cliente, semilla in zip(clientes, semillas):
            trabajar(cliente, semilla)
    return errores


# --- Propiedad principal ------------------------------------------------------------

@pytest.mark.parametrize("semilla", [7, 2026])
def test_propiedad_ningun_estado_imposible(app_aislada, semilla):
    """5 usuarios x 6 rondas x 40 acciones mezcladas (secuencial y en paralelo): 0 violaciones."""
    app = app_aislada
    azar = random.Random(semilla)
    clientes = crear_clientes(app, 5)
    referencia = foto(app)
    assert revisar(app, referencia) == []

    for numero in range(6):
        errores = ronda(app, clientes, azar, acciones=40, en_paralelo=numero % 2 == 1)
        assert errores == [], f"ronda {numero}: {errores[:5]}"
        # Pasa el tiempo: algunos pedidos pendientes vencen y se cancelan solos.
        if azar.random() < 0.5:
            ejecutar(app, "UPDATE pedidos SET creado = datetime('now', '-1 hour') WHERE estado = 'pendiente'")
        violaciones = revisar(app, referencia)
        assert violaciones == [], f"ronda {numero}: " + "; ".join(map(str, violaciones))

    # La prueba tiene que haber recorrido los caminos interesantes, no solo errores.
    estados = {p["estado"] for p in consultar(app, "SELECT estado FROM pedidos")}
    assert {"pagada", "cancelada"} <= estados, estados


def test_carrera_mismo_cupon_y_ultimo_stock(app_aislada):
    """Carreras: 8 checkouts a la vez del mismo usuario y de varios por la última unidad."""
    app = app_aislada
    clientes = crear_clientes(app, 6)
    ejecutar(app, "UPDATE productos SET stock = 1 WHERE id = 4")
    referencia = foto(app)
    for c in clientes:
        post(c, "/carrito/agregar", {"producto_id": 4, "cantidad": 1})
        post(c, "/carrito/cupon", {"codigo": "BIENVENIDA10"})
    # El mismo usuario en varias pestañas a la vez: clientes nuevos con su misma cookie de sesión.
    pestanas = []
    for _ in range(3):
        copia = app.test_client()
        copia.prohibidos = clientes[0].prohibidos
        copia.set_cookie("session", clientes[0].get_cookie("session").value)
        pestanas.append(copia)

    barrera = threading.Barrier(len(clientes) + len(pestanas))
    respuestas = []

    def comprar(cliente):
        barrera.wait()
        respuestas.append(post(cliente, "/pedidos/checkout").status_code)

    hilos = [threading.Thread(target=comprar, args=(c,)) for c in clientes + pestanas]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert all(codigo < 500 for codigo in respuestas), respuestas
    vendidos = consultar(app, "SELECT COUNT(*) AS n FROM pedidos WHERE estado != 'cancelada'")[0]["n"]
    assert vendidos == 1, "se vendió más de la última unidad"
    assert revisar(app, referencia) == []


# --- Los oráculos sí detectan estados imposibles ------------------------------------

def _pedido_pagado(app):
    clientes = crear_clientes(app, 1)
    post(clientes[0], "/carrito/agregar", {"producto_id": 1, "cantidad": 2})
    post(clientes[0], "/carrito/cupon", {"codigo": "BIENVENIDA10"})
    post(clientes[0], "/pedidos/checkout")
    pedido = consultar(app, "SELECT id FROM pedidos")[0]["id"]
    post(clientes[0], f"/pedidos/{pedido}/pagar-simulado")
    assert consultar(app, "SELECT estado FROM pedidos")[0]["estado"] == "pagada"
    return pedido


def _sin_checks(app, sql, parametros=()):
    """Escribe en la base salteando los CHECK (simula una base corrompida)."""
    with app.app_context():
        db = get_db()
        db.execute("PRAGMA ignore_check_constraints = ON")
        db.execute(sql, parametros)
        db.commit()


ROTURAS = [
    ("a", "UPDATE pedidos SET total = total - 1"),
    ("a", "UPDATE pedido_items SET precio_unitario = precio_unitario + 100"),
    ("b", "UPDATE productos SET stock = -1 WHERE id = 2"),
    ("c", "UPDATE productos SET stock = stock + 1 WHERE id = 1"),
    ("d", "INSERT INTO pedidos (usuario_id, estado, subtotal, descuento, total, cupon_id, direccion_envio) "
          "SELECT usuario_id, 'pendiente', subtotal, descuento, total, cupon_id, direccion_envio FROM pedidos"),
    ("e", "UPDATE pedidos SET pagado = NULL"),
    ("e", "UPDATE pedidos SET direccion_envio = ''"),
    ("g", "UPDATE productos SET precio_centavos = 12.5 WHERE id = 3"),
    ("g", "UPDATE productos SET precio_centavos = 0 WHERE id = 3"),
    ("h", "UPDATE usuarios SET rol = 'superadmin'"),
]


@pytest.mark.parametrize("oraculo,sql", ROTURAS)
def test_cada_oraculo_detecta_su_rotura(app_aislada, oraculo, sql):
    app = app_aislada
    _pedido_pagado(app)
    referencia = foto(app)
    assert revisar(app, referencia) == []
    _sin_checks(app, sql)
    encontrados = {v.oraculo for v in revisar(app, referencia)}
    assert oraculo in encontrados, encontrados


def test_oraculo_pago_sin_flujo_y_cancelado_sin_devolver(app_aislada):
    app = app_aislada
    clientes = crear_clientes(app, 1)
    post(clientes[0], "/carrito/agregar", {"producto_id": 1, "cantidad": 3})
    post(clientes[0], "/pedidos/checkout")
    referencia = foto(app)
    # (e) marcado pagado a mano, sin aviso ni pago simulado en el registro.
    ejecutar(app, "UPDATE pedidos SET estado = 'pagada', pagado = CURRENT_TIMESTAMP")
    assert {v.oraculo for v in revisar(app, referencia)} == {"e"}
    assert revisar(app, referencia, con_registro=False) == []
    # (f) cancelado sin devolver el stock.
    ejecutar(app, "UPDATE pedidos SET estado = 'cancelada', pagado = NULL")
    assert {v.oraculo for v in revisar(app, referencia)} == {"f"}


# --- Oráculo de fuga ----------------------------------------------------------------

def test_oraculo_de_fuga_a_nunca_ve_datos_de_b(app_aislada):
    """A recorre todo, incluso los pedidos de B: ninguna respuesta trae las marcas de B.

    Cada respuesta la revisa ClienteVigilado (conftest) con las marcas de B como prohibidas.
    """
    app = app_aislada
    cliente_a, cliente_b = crear_clientes(app, 2)
    for cliente in (cliente_b, cliente_a):
        post(cliente, "/carrito/agregar", {"producto_id": 2, "cantidad": 1})
        post(cliente, "/pedidos/checkout")
    pedido_b = consultar(app, "SELECT p.id FROM pedidos p JOIN usuarios u ON u.id = p.usuario_id "
                              "WHERE u.email = 'u1@prop.test'")[0]["id"]
    rutas_get = ["/", "/carrito/", "/perfil/", "/pedidos/", f"/pedidos/{pedido_b}", f"/pedidos/{pedido_b}/pagar",
                 "/productos/2", "/admin/", "/?q=DIRECCION-UNICA", "/?q=NOMBRE-UNICO-1"]
    for ruta in rutas_get:
        cliente_a.get(ruta)
    for ruta in (f"/pedidos/{pedido_b}/cancelar", f"/pedidos/{pedido_b}/pagar-simulado"):
        assert post(cliente_a, ruta).status_code == 404
    post(cliente_a, "/perfil/", {"nombre": "x", "direccion": "y", "usuario_id": "2"})
    assert consultar(app, "SELECT nombre FROM usuarios WHERE email = 'u1@prop.test'")[0]["nombre"] == marcas(1)[0]
    assert revisar(app) == []


# --- Comando ------------------------------------------------------------------------

def test_comando_oraculos(app_aislada):
    app = app_aislada
    _pedido_pagado(app)
    ruta = app.config["DATABASE"]
    corredor = app.test_cli_runner()
    resultado = corredor.invoke(args=["oraculos", "--db", ruta])
    assert resultado.exit_code == 0, resultado.output
    assert "OK" in resultado.output
    _sin_checks(app, "UPDATE pedidos SET total = 5")
    resultado = corredor.invoke(args=["oraculos", "--db", ruta])
    assert resultado.exit_code == 1
    assert "[a] pedido 1: total 5" in resultado.output


def test_sin_direccion_no_hay_pedido(app_aislada):
    """En la base de producción hubo pedidos pagados sin dirección de envío (código viejo).
    Con el código actual, sin dirección el checkout no crea pedido."""
    app = app_aislada
    (cliente,) = crear_clientes(app, 1)
    ejecutar(app, "UPDATE usuarios SET direccion = ''")
    post(cliente, "/carrito/agregar", {"producto_id": 1, "cantidad": 1})
    post(cliente, "/pedidos/checkout")
    assert consultar(app, "SELECT COUNT(*) AS n FROM pedidos")[0]["n"] == 0
    assert revisar(app) == []
