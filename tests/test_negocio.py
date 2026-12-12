"""Fallas de lógica de negocio encontradas por el revisor (ver 02_negocio.md).

Cada prueba reproduce el ataque y verifica que la tienda lo frena.
"""

import sqlite3
import threading

from conftest import consultar, ejecutar, post, token


# --- 1. Reseña doble por carrera ------------------------------------------------------

def test_resena_doble_por_carrera_queda_una_sola(app, cliente_a):
    """40 envíos a la vez con la misma sesión: la base guarda una sola reseña."""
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

    post(cliente_a, "/resenas/1", {"texto": "la original"})
    with app.app_context():
        db = get_db()
        db.execute("DROP INDEX resenas_usuario_producto")
        db.execute("INSERT INTO resenas (producto_id, usuario_id, texto) SELECT producto_id, usuario_id, 'copia' FROM resenas")
        db.commit()
        init_db()
    filas = consultar(app, "SELECT texto FROM resenas WHERE producto_id = 1")
    assert [f["texto"] for f in filas] == ["la original"]
