"""Refuerzo después del informe de Faraday.

- Verificador de despliegue (scripts/verificar_despliegue.py): detecta una tienda vieja.
- Sesión de admin más corta: vence a los 30 minutos sin actividad.
- Botón "Cerrar todas mis sesiones": anula también las cookies copiadas.
- Contraseña de 10 caracteres como mínimo, al registrarse y al cambiarla.
"""

import importlib.util
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from conftest import CLAVE, consultar, logueado, login, post, registrar
from tienda import seguridad

RAIZ = Path(__file__).resolve().parent.parent


def _cargar_verificador():
    spec = importlib.util.spec_from_file_location("verificar_despliegue", RAIZ / "scripts" / "verificar_despliegue.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


verificador = _cargar_verificador()


class _Servidor:
    """Levanta una app WSGI en 127.0.0.1, en un puerto libre que elige el sistema."""

    def __init__(self, app_wsgi):
        self.servidor = make_server("127.0.0.1", 0, app_wsgi, threaded=True)
        self.url = f"http://127.0.0.1:{self.servidor.server_port}"
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)

    def __enter__(self):
        self.hilo.start()
        return self.url

    def __exit__(self, *_):
        self.servidor.shutdown()
        self.servidor.server_close()


# --- 1. Verificador de despliegue ------------------------------------------------

def test_verificador_aprueba_la_tienda_actual(app, capsys):
    with _Servidor(app) as url:
        codigo = verificador.main([url])
    salida = capsys.readouterr().out
    assert codigo == 0, salida
    assert "❌" not in salida
    assert "✅ Los" in salida


def _tienda_vieja(environ, responder):
    """Imita la versión vieja: sin headers de seguridad, 500 con ids gigantes y /.env servido."""
    ruta = environ["PATH_INFO"]
    if ruta.startswith("/productos/"):
        responder("500 INTERNAL SERVER ERROR", [("Content-Type", "text/html")])
        return [b"Internal Server Error"]
    if ruta == "/.env":
        responder("200 OK", [("Content-Type", "text/plain")])
        return [b"SECRET_KEY=ups"]
    if ruta.endswith("/pagar-simulado"):
        responder("200 OK", [("Content-Type", "text/html")])
        return [b"pagado"]
    responder("200 OK", [("Content-Type", "text/html"), ("Set-Cookie", "session=abc; Path=/")])
    return [b"<h1>Tienda</h1>"]


def test_verificador_detecta_una_tienda_vieja(capsys):
    with _Servidor(_tienda_vieja) as url:
        codigo = verificador.main([url])
    salida = capsys.readouterr().out
    assert codigo == 1
    for texto in ("❌ /productos/99999999999999999999", "❌ Header Content-Security-Policy",
                  "❌ Header Permissions-Policy", "❌ Cookie de sesión con HttpOnly",
                  "❌ GET /pedidos/1/pagar-simulado", "❌ /.env", "FALLARON"):
        assert texto in salida, texto


def test_verificador_falla_si_no_hay_tienda(capsys):
    # Un puerto donde no escucha nadie: tiene que fallar, nunca dar todo verde.
    with _Servidor(_tienda_vieja) as url:
        pass
    assert verificador.main([url]) == 1
    assert "❌ La tienda responde" in capsys.readouterr().out


def test_verificador_solo_hace_get(app):
    metodos = []

    def espia(environ, responder):
        metodos.append(environ["REQUEST_METHOD"])
        return app(environ, responder)

    with _Servidor(espia) as url:
        verificador.verificar(url)
    assert metodos and set(metodos) == {"GET"}
    # No creó cuentas ni pedidos.
    assert consultar(app, "SELECT COUNT(*) AS n FROM usuarios")[0]["n"] == 0
    assert consultar(app, "SELECT COUNT(*) AS n FROM pedidos")[0]["n"] == 0


def test_verificador_exige_url():
    assert verificador.main([]) == 2
    assert verificador.main(["127.0.0.1:8000"]) == 2


# --- 2. Sesión de admin más corta ------------------------------------------------

def _hace(cliente, segundos):
    """Simula que el último pedido de la sesión fue hace `segundos`."""
    with cliente.session_transaction() as sesion:
        sesion["actividad"] = sesion["actividad"] - segundos


def test_admin_vence_a_los_30_minutos_sin_actividad(admin):
    assert admin.get("/admin/").status_code == 200
    _hace(admin, seguridad.INACTIVIDAD_ADMIN + 60)
    respuesta = admin.get("/admin/")
    assert respuesta.status_code == 302 and "/login" in respuesta.headers["Location"]
    # Y no vuelve: la sesión quedó borrada.
    assert admin.get("/admin/").status_code == 302
    assert "inactividad" in admin.get("/login").get_data(as_text=True)


def test_admin_activo_sigue_adentro(admin):
    _hace(admin, seguridad.INACTIVIDAD_ADMIN - 120)
    assert admin.get("/admin/").status_code == 200
    # Cada pedido renueva la marca: 25 minutos después del último sigue adentro.
    _hace(admin, seguridad.INACTIVIDAD_ADMIN - 300)
    assert admin.get("/admin/").status_code == 200


def test_admin_con_cookie_sin_marca_de_actividad_queda_afuera(admin):
    # Cookies de admin de antes de este cambio (sin "actividad"): se dan por vencidas.
    with admin.session_transaction() as sesion:
        sesion.pop("actividad")
    assert admin.get("/admin/").status_code == 302


def test_cliente_no_vence_a_los_30_minutos(cliente_a):
    assert seguridad.INACTIVIDAD_ADMIN < seguridad.INACTIVIDAD_CLIENTE
    _hace(cliente_a, seguridad.INACTIVIDAD_ADMIN + 60)
    assert logueado(cliente_a)
    _hace(cliente_a, seguridad.INACTIVIDAD_CLIENTE + 60)
    assert not logueado(cliente_a)


# --- 3. Cerrar todas mis sesiones -----------------------------------------------

def test_cerrar_todas_mis_sesiones_anula_cookies_copiadas(app, cliente_a):
    copia = app.test_client()
    copia.set_cookie("session", cliente_a.get_cookie("session").value)
    assert logueado(copia)

    # El botón está en el perfil.
    assert "Cerrar todas mis sesiones" in cliente_a.get("/perfil/").get_data(as_text=True)
    antes = consultar(app, "SELECT ver_sesion FROM usuarios WHERE email = 'a@prueba.test'")[0]["ver_sesion"]
    respuesta = post(cliente_a, "/perfil/cerrar-sesiones")
    assert respuesta.status_code == 302 and "/login" in respuesta.headers["Location"]
    despues = consultar(app, "SELECT ver_sesion FROM usuarios WHERE email = 'a@prueba.test'")[0]["ver_sesion"]
    assert despues == antes + 1

    assert not logueado(cliente_a)
    assert not logueado(copia)
    # Puede volver a entrar normalmente.
    login(cliente_a, "a@prueba.test", CLAVE)
    assert logueado(cliente_a)


def test_cerrar_todas_mis_sesiones_exige_csrf_y_post(app, cliente_a):
    assert cliente_a.post("/perfil/cerrar-sesiones", data={}).status_code == 400
    assert cliente_a.get("/perfil/cerrar-sesiones").status_code == 405
    assert logueado(cliente_a)


def test_cerrar_todas_mis_sesiones_sin_login(anon):
    respuesta = post(anon, "/perfil/cerrar-sesiones")
    assert respuesta.status_code == 302 and "/login" in respuesta.headers["Location"]


# --- 4. Contraseña de 10 caracteres como mínimo ----------------------------------

@pytest.mark.parametrize("clave", ["corta", "123456789", "nueve-car"])
def test_registro_rechaza_contrasenas_de_menos_de_10(app, anon, clave):
    respuesta = registrar(anon, "corta@prueba.test", clave=clave)
    assert respuesta.status_code == 200
    assert "La contraseña debe tener entre 10 y 128 caracteres." in respuesta.get_data(as_text=True)
    assert consultar(app, "SELECT id FROM usuarios WHERE email = 'corta@prueba.test'") == []


def test_registro_acepta_10_caracteres(app, anon):
    assert registrar(anon, "diez@prueba.test", clave="1234567890").status_code == 302
    assert logueado(anon)
    assert 'minlength="10"' in app.test_client().get("/registro").get_data(as_text=True)


def _cambiar(cliente, actual, nueva):
    return post(cliente, "/perfil/clave", {"clave_actual": actual, "clave_nueva": nueva}, follow_redirects=True)


def test_cambiar_contrasena_exige_10_caracteres(app, cliente_a):
    texto = _cambiar(cliente_a, CLAVE, "corta123").get_data(as_text=True)
    assert "La contraseña debe tener entre 10 y 128 caracteres." in texto
    # Sigue valiendo la contraseña vieja.
    otro = app.test_client()
    login(otro, "a@prueba.test", CLAVE)
    assert logueado(otro)


def test_cambiar_contrasena_exige_la_actual(app, cliente_a):
    texto = _cambiar(cliente_a, "no-es-la-actual", "nueva-clave-segura").get_data(as_text=True)
    assert "La contraseña actual no es correcta." in texto
    otro = app.test_client()
    login(otro, "a@prueba.test", "nueva-clave-segura")
    assert not logueado(otro)


def test_cambiar_contrasena_cierra_las_demas_sesiones(app, cliente_a):
    copia = app.test_client()
    copia.set_cookie("session", cliente_a.get_cookie("session").value)
    assert logueado(copia)

    texto = _cambiar(cliente_a, CLAVE, "nueva-clave-segura").get_data(as_text=True)
    assert "Contraseña cambiada" in texto
    assert logueado(cliente_a)       # este navegador sigue adentro
    assert not logueado(copia)       # la cookie copiada ya no sirve

    viejo = app.test_client()
    login(viejo, "a@prueba.test", CLAVE)
    assert not logueado(viejo)
    nuevo = app.test_client()
    login(nuevo, "a@prueba.test", "nueva-clave-segura")
    assert logueado(nuevo)


def test_cambiar_contrasena_limita_intentos(cliente_a):
    for _ in range(5):
        _cambiar(cliente_a, "mal-mal-mal", "nueva-clave-segura")
    assert post(cliente_a, "/perfil/clave", {"clave_actual": CLAVE, "clave_nueva": "nueva-clave-segura"}).status_code == 429
