"""Fallas de lógica de negocio encontradas por el revisor (ver 02_negocio.md).

Cada prueba reproduce el ataque y verifica que la tienda lo frena.
"""

import sqlite3
import threading

from conftest import comprar_y_pagar, consultar, ejecutar, post, token


# --- 1. Reseña doble por carrera ------------------------------------------------------

def test_resena_doble_por_carrera_queda_una_sola(app, cliente_a):
    """40 envíos a la vez con la misma sesión: la base guarda una sola reseña."""
    comprar_y_pagar(cliente_a, app, 1)
    csrf = token(cliente_a)
    with cliente_a.session_transaction() as sesion:
        datos_sesion = dict(sesion)
    barrera = threading.Barrier(20)
    errores = []

    def publicar():
        cliente = app.test_client()
        with cliente.session_transaction() as sesion:
            sesion.update(datos_sesion)
        barrera.wait()
        try:
            respuesta = cliente.post("/resenas/1", data={"texto": "spam", "csrf": csrf})
            if respuesta.status_code != 302:
                errores.append(respuesta.status_code)
        except Exception as error:  # noqa: BLE001 - se reporta abajo
            errores.append(repr(error))

    hilos = [threading.Thread(target=publicar) for _ in range(20)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()

    assert errores == []
    filas = consultar(app, "SELECT COUNT(*) AS n FROM resenas WHERE producto_id = 1")
    assert filas[0]["n"] == 1


def test_la_base_rechaza_una_segunda_resena(app, cliente_a):
    comprar_y_pagar(cliente_a, app, 1)
    post(cliente_a, "/resenas/1", {"texto": "primera"})
    usuario = consultar(app, "SELECT usuario_id FROM resenas")[0]["usuario_id"]
    try:
        ejecutar(app, "INSERT INTO resenas (producto_id, usuario_id, texto) VALUES (1, ?, 'otra')", (usuario,))
    except sqlite3.IntegrityError:
        pass
    else:
        raise AssertionError("la base aceptó dos reseñas del mismo usuario y producto")


def test_base_vieja_con_duplicados_se_limpia_al_iniciar(app, cliente_a):
    """Una base de antes del arreglo, con reseñas repetidas: al iniciar queda la más vieja."""
    from tienda.db import get_db, init_db

    comprar_y_pagar(cliente_a, app, 1)
    post(cliente_a, "/resenas/1", {"texto": "la original"})
    with app.app_context():
        db = get_db()
        db.execute("DROP INDEX resenas_usuario_producto")
        db.execute("INSERT INTO resenas (producto_id, usuario_id, texto) SELECT producto_id, usuario_id, 'copia' FROM resenas")
        db.commit()
        init_db()
    filas = consultar(app, "SELECT texto FROM resenas WHERE producto_id = 1")
    assert [f["texto"] for f in filas] == ["la original"]


# --- 2. Acaparar stock: pedir todo, cancelar o dejar vencer, repetir ------------------

TERMO = 4  # stock inicial 10


def _pedir_todos_los_termos(cliente):
    from conftest import agregar, checkout

    agregar(cliente, TERMO, 10)
    return checkout(cliente)


def test_cancelar_y_repedir_sin_fin_se_frena(app, cliente_b):
    for _ in range(3):
        pedido_id = _pedir_todos_los_termos(cliente_b)
        assert pedido_id is not None
        post(cliente_b, f"/pedidos/{pedido_id}/cancelar")

    assert _pedir_todos_los_termos(cliente_b) is None
    assert consultar(app, "SELECT stock FROM productos WHERE id = ?", (TERMO,))[0]["stock"] == 10
    html = cliente_b.get("/carrito/").get_data(as_text=True)
    assert "esperá un rato" in html


def test_dejar_vencer_tambien_cuenta(app, cliente_b):
    for _ in range(3):
        assert _pedir_todos_los_termos(cliente_b) is not None
        ejecutar(app, "UPDATE pedidos SET creado = datetime('now', '-16 minutes') WHERE estado = 'pendiente'")
        cliente_b.get("/pedidos/")  # libera los vencidos

    assert _pedir_todos_los_termos(cliente_b) is None
    assert consultar(app, "SELECT stock FROM productos WHERE id = ?", (TERMO,))[0]["stock"] == 10


def test_pasada_la_hora_puede_volver_a_pedir(app, cliente_b):
    for _ in range(3):
        post(cliente_b, f"/pedidos/{_pedir_todos_los_termos(cliente_b)}/cancelar")
    ejecutar(app, "UPDATE pedidos SET creado = datetime('now', '-61 minutes')")
    assert _pedir_todos_los_termos(cliente_b) is not None


def test_el_freno_es_por_cuenta(app, cliente_a, cliente_b):
    for _ in range(3):
        post(cliente_b, f"/pedidos/{_pedir_todos_los_termos(cliente_b)}/cancelar")
    assert _pedir_todos_los_termos(cliente_a) is not None


# --- 5. Pago aprobado que llega tarde --------------------------------------------------

def test_pago_tardio_queda_anotado_para_devolver(app, cliente_b, tmp_path):
    import json

    from conftest import comprar
    from tienda.pedidos import firmar

    archivo = tmp_path / "registro.jsonl"
    app.config["REGISTRO_ARCHIVO"] = str(archivo)
    app.extensions["registro"]["archivo"] = str(archivo)

    pedido_id = comprar(cliente_b, app)
    total = consultar(app, "SELECT total FROM pedidos WHERE id = ?", (pedido_id,))[0]["total"]
    ejecutar(app, "UPDATE pedidos SET creado = datetime('now', '-16 minutes') WHERE id = ?", (pedido_id,))
    cuerpo = json.dumps({"pedido_id": pedido_id, "monto": total, "estado": "aprobado"}).encode()
    with app.app_context():
        firma = firmar(cuerpo)
    respuesta = app.test_client().post("/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firma})

    assert respuesta.status_code == 400
    lineas = [json.loads(linea) for linea in archivo.read_text().splitlines()]
    avisos = [linea["aviso"] for linea in lineas if "aviso" in linea]
    assert avisos == [{"tipo": "cobrado_sin_pedido", "pedido_id": pedido_id, "monto": total, "accion": "devolver"}]
