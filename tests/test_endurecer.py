"""Pruebas del endurecimiento extra (tienda/endurecer.py y gunicorn.conf.py)."""

import pathlib

import pytest

from tests.conftest import CLAVE, login, registrar

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def test_headers_de_aislamiento_entre_origenes(app):
    respuesta = app.test_client().get("/")
    assert respuesta.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert respuesta.headers["Cross-Origin-Resource-Policy"] == "same-origin"


@pytest.mark.parametrize("ruta", ["/admin/", "/perfil/", "/pedidos/", "/carrito/"])
def test_secciones_privadas_sin_cache_aun_sin_sesion(app, ruta):
    respuesta = app.test_client().get(ruta)
    assert respuesta.headers.get("Cache-Control") == "no-store"


def test_sin_cache_con_sesion_iniciada(app):
    cliente = app.test_client()
    registrar(cliente, "cache@tienda.test")
    login(cliente, "cache@tienda.test", CLAVE)
    assert cliente.get("/").headers.get("Cache-Control") == "no-store"


def test_pedido_demasiado_grande_da_413_en_espanol(app):
    assert app.config["MAX_CONTENT_LENGTH"] <= 3 * 1024 * 1024
    respuesta = app.test_client().post("/login", data={"x": "a" * (app.config["MAX_CONTENT_LENGTH"] + 1)})
    assert respuesta.status_code == 413
    assert "muy grande" in respuesta.get_data(as_text=True)


def test_header_server_neutralizado_en_gunicorn():
    import runpy

    import gunicorn.http.wsgi

    original = gunicorn.http.wsgi.SERVER
    try:
        runpy.run_path(str(RAIZ / "gunicorn.conf.py"))
        assert gunicorn.http.wsgi.SERVER == "tienda"
        assert "gunicorn" not in gunicorn.http.wsgi.SERVER.lower()
    finally:
        gunicorn.http.wsgi.SERVER = original


@pytest.mark.parametrize("metodo", ["TRACE", "TRACK", "PROPFIND", "PUT", "DELETE", "CONNECT"])
@pytest.mark.parametrize("ruta", ["/", "/no-existe", "/login"])
def test_metodos_raros_dan_405(app, metodo, ruta):
    respuesta = app.test_client().open(ruta, method=metodo)
    assert respuesta.status_code == 405
    assert "TRACE" not in respuesta.headers.get("Allow", "")


def test_metodos_normales_siguen_andando(app):
    cliente = app.test_client()
    assert cliente.get("/").status_code == 200
    assert cliente.head("/").status_code == 200
    assert cliente.options("/").status_code == 200


def test_produccion_no_arranca_sin_secretos(app, monkeypatch):
    from tienda import create_app

    monkeypatch.setenv("COOKIE_SEGURA", "1")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()

    monkeypatch.setenv("SECRET_KEY", "clave-secreta-solo-para-pruebas-0123456789")
    monkeypatch.delenv("PAGO_SECRETO", raising=False)
    with pytest.raises(RuntimeError, match="PAGO_SECRETO"):
        create_app()

    monkeypatch.setenv("PAGO_SECRETO", "secreto-pasarela-solo-para-pruebas-987654")
    assert create_app().config["SESSION_COOKIE_SECURE"] is True
