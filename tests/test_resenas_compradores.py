"""Reseñas: solo puede reseñar un producto quien lo compró y lo pagó."""

from conftest import agregar, checkout, comprar, consultar, pagar_simulado, post, productos_con_stock


def test_no_puede_resenar_sin_comprar(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    respuesta = post(cliente_a, f"/resenas/{producto}", {"texto": "no compré esto"})
    assert respuesta.status_code == 302
    assert consultar(app, "SELECT id FROM resenas") == []


def test_puede_resenar_con_pedido_pagado(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    pedido_id = comprar(cliente_a, app)
    pagar_simulado(cliente_a, pedido_id)
    respuesta = post(cliente_a, f"/resenas/{producto}", {"texto": "muy bueno"})
    assert respuesta.status_code == 302
    filas = consultar(app, "SELECT texto FROM resenas WHERE producto_id = ?", (producto,))
    assert len(filas) == 1 and filas[0]["texto"] == "muy bueno"


def test_pedido_sin_pagar_no_alcanza(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    agregar(cliente_a, producto, 1)
    checkout(cliente_a)  # queda pendiente, no se paga
    respuesta = post(cliente_a, f"/resenas/{producto}", {"texto": "todavía no pagué"})
    assert respuesta.status_code == 302
    assert consultar(app, "SELECT id FROM resenas") == []


def test_resena_sin_login_manda_a_login(app, anon):
    producto = productos_con_stock(app)[0]["id"]
    respuesta = post(anon, f"/resenas/{producto}", {"texto": "anónimo"})
    assert respuesta.status_code in (302, 401, 403)
    assert consultar(app, "SELECT id FROM resenas") == []
