"""Pruebas que faltaban (ver informe de cobertura y "romper a propósito").

1. El precio de cada renglón del pedido (pedido_items.precio_unitario) sale de la
   base, aunque el cliente mande precios inventados en el carrito y en el checkout.
2. Editar producto (admin): el admin lo cambia; un cliente recibe 403; sin sesión, al login.
3. Baja y reactivación de producto: desaparece / vuelve al catálogo; un cliente no puede.
"""

from conftest import agregar, consultar, post, productos_con_stock


# --- 1. Precio de los renglones del pedido ----------------------------------------

def test_precio_unitario_de_los_renglones_sale_de_la_base(app, cliente_a):
    productos = productos_con_stock(app)[:2]
    assert len(productos) == 2
    for producto in productos:
        agregar(cliente_a, producto["id"], 2, precio="1", precio_unitario="1", precio_centavos="1")

    respuesta = post(
        cliente_a,
        "/pedidos/checkout",
        {"precio": "1", "precio_unitario": "1", "precio_centavos": "1", "total": "1", "subtotal": "1"},
    )
    assert respuesta.status_code == 302
    pedido = consultar(app, "SELECT id, subtotal, total FROM pedidos ORDER BY id DESC LIMIT 1")
    assert pedido, "no se creó el pedido"
    pedido = pedido[0]

    renglones = consultar(
        app,
        "SELECT producto_id, precio_unitario, cantidad FROM pedido_items WHERE pedido_id = ? ORDER BY producto_id",
        (pedido["id"],),
    )
    assert len(renglones) == 2
    precios_base = {p["id"]: p["precio_centavos"] for p in productos}
    for renglon in renglones:
        assert renglon["precio_unitario"] == precios_base[renglon["producto_id"]], (
            "el precio del renglón no es el de la base"
        )
        assert renglon["cantidad"] == 2

    esperado = sum(precios_base[p["id"]] * 2 for p in productos)
    assert pedido["subtotal"] == esperado
    assert pedido["total"] == esperado  # sin cupón
    assert sum(r["precio_unitario"] * r["cantidad"] for r in renglones) == pedido["subtotal"]


# --- 2. Editar producto -------------------------------------------------------------

def _producto(app):
    return productos_con_stock(app)[0]


def _fila(app, producto_id):
    return consultar(
        app, "SELECT nombre, precio_centavos, stock, activo FROM productos WHERE id = ?", (producto_id,)
    )[0]


DATOS_EDICION = {"nombre": "Salsa editada", "descripcion": "Nueva descripción", "precio": "1234,50", "stock": "7"}


def test_admin_edita_producto(app, admin):
    producto = _producto(app)
    ruta = f"/admin/productos/{producto['id']}/editar"
    respuesta = post(admin, ruta, DATOS_EDICION)
    assert respuesta.status_code == 302
    fila = _fila(app, producto["id"])
    assert fila["nombre"] == "Salsa editada"
    assert fila["precio_centavos"] == 123450
    assert fila["stock"] == 7


def test_admin_editar_sin_csrf_no_cambia_nada(app, admin):
    producto = _producto(app)
    antes = _fila(app, producto["id"])
    respuesta = admin.post(f"/admin/productos/{producto['id']}/editar", data=DATOS_EDICION)
    assert respuesta.status_code == 400
    assert _fila(app, producto["id"]) == antes


def test_admin_editar_con_datos_malos_no_cambia_nada(app, admin):
    producto = _producto(app)
    antes = _fila(app, producto["id"])
    ruta = f"/admin/productos/{producto['id']}/editar"
    for malo in ({"precio": "0"}, {"precio": "-5"}, {"nombre": ""}, {"stock": "-1"}):
        respuesta = post(admin, ruta, dict(DATOS_EDICION, **malo))
        assert respuesta.status_code == 400, malo
    assert _fila(app, producto["id"]) == antes


def test_cliente_no_puede_editar_producto(app, cliente_a):
    producto = _producto(app)
    antes = _fila(app, producto["id"])
    ruta = f"/admin/productos/{producto['id']}/editar"
    assert cliente_a.get(ruta).status_code == 403
    assert post(cliente_a, ruta, DATOS_EDICION).status_code == 403
    assert _fila(app, producto["id"]) == antes


def test_anonimo_que_edita_va_al_login(app, anon):
    producto = _producto(app)
    antes = _fila(app, producto["id"])
    ruta = f"/admin/productos/{producto['id']}/editar"
    respuesta = anon.get(ruta)
    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]
    respuesta = post(anon, ruta, DATOS_EDICION)
    assert respuesta.status_code in (302, 400)
    if respuesta.status_code == 302:
        assert "/login" in respuesta.headers["Location"]
    assert _fila(app, producto["id"]) == antes


# --- 3. Baja y reactivación ----------------------------------------------------------

def _en_catalogo(anon, producto_id):
    html = anon.get("/").get_data(as_text=True)
    return f"/productos/{producto_id}\"" in html


def test_admin_da_de_baja_y_reactiva(app, admin, anon):
    producto = _producto(app)
    assert _en_catalogo(anon, producto["id"])

    assert post(admin, f"/admin/productos/{producto['id']}/baja").status_code == 302
    assert _fila(app, producto["id"])["activo"] == 0
    assert not _en_catalogo(anon, producto["id"])
    assert anon.get(f"/productos/{producto['id']}").status_code == 404

    assert post(admin, f"/admin/productos/{producto['id']}/reactivar").status_code == 302
    assert _fila(app, producto["id"])["activo"] == 1
    assert _en_catalogo(anon, producto["id"])
    assert anon.get(f"/productos/{producto['id']}").status_code == 200


def test_producto_dado_de_baja_no_se_puede_agregar_al_carrito(app, admin, cliente_a):
    producto = _producto(app)
    post(admin, f"/admin/productos/{producto['id']}/baja")
    agregar(cliente_a, producto["id"], 1)
    assert not consultar(app, "SELECT 1 FROM carrito_items WHERE producto_id = ?", (producto["id"],))


def test_baja_sin_csrf_no_hace_nada(app, admin):
    producto = _producto(app)
    assert admin.post(f"/admin/productos/{producto['id']}/baja").status_code == 400
    assert _fila(app, producto["id"])["activo"] == 1


def test_cliente_no_puede_dar_de_baja_ni_reactivar(app, admin, cliente_a, anon):
    producto = _producto(app)
    assert post(cliente_a, f"/admin/productos/{producto['id']}/baja").status_code == 403
    assert _fila(app, producto["id"])["activo"] == 1
    assert _en_catalogo(anon, producto["id"])

    post(admin, f"/admin/productos/{producto['id']}/baja")
    assert post(cliente_a, f"/admin/productos/{producto['id']}/reactivar").status_code == 403
    assert _fila(app, producto["id"])["activo"] == 0


def test_anonimo_no_puede_dar_de_baja(app, anon):
    producto = _producto(app)
    respuesta = post(anon, f"/admin/productos/{producto['id']}/baja")
    assert respuesta.status_code in (302, 400)
    if respuesta.status_code == 302:
        assert "/login" in respuesta.headers["Location"]
    assert _fila(app, producto["id"])["activo"] == 1
