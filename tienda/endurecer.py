"""Endurecimiento extra de la app: headers de aislamiento, caché, métodos HTTP y
arranque seguro en producción.

Todo se engancha desde registrar(app), llamada una sola vez en create_app.
"""

import os

from flask import abort, request

# Métodos HTTP que la tienda usa. Cualquier otro (TRACE, TRACK, PROPFIND, PUT...)
# se corta con 405 antes de llegar a las rutas, aunque la ruta no exista.
METODOS_PERMITIDOS = frozenset({"GET", "HEAD", "POST", "OPTIONS"})

# Secciones con datos personales: nunca se guardan en caché, ni siquiera la
# redirección al login que ve un visitante sin sesión.
RUTAS_PRIVADAS = ("/admin", "/perfil", "/pedidos", "/carrito")


def _revisar_secretos(app):
    """En producción (COOKIE_SEGURA=1) no se arranca sin secretos fijos.

    Sin SECRET_KEY / PAGO_SECRETO la app inventa claves al azar: las sesiones y los
    avisos de pago dejarían de valer en cada reinicio, y es señal de mala configuración.
    """
    if not app.config.get("SESSION_COOKIE_SECURE"):
        return
    faltan = [nombre for nombre in ("SECRET_KEY", "PAGO_SECRETO") if not os.environ.get(nombre)]
    if faltan:
        raise RuntimeError(
            "Configuración insegura: con COOKIE_SEGURA=1 hay que definir "
            + " y ".join(faltan)
            + " en el entorno. La app no arranca sin ellos."
        )


def _cortar_metodos_raros():
    if request.method not in METODOS_PERMITIDOS:
        abort(405, valid_methods=sorted(METODOS_PERMITIDOS))


def _es_privada(ruta):
    return any(ruta == base or ruta.startswith(base + "/") for base in RUTAS_PRIVADAS)


def _headers_extra(respuesta):
    # Aislamiento entre orígenes: otra pestaña de otro sitio no puede tener una
    # referencia a nuestra ventana, y nuestros recursos no se cargan desde otros sitios.
    respuesta.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    respuesta.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    # La caché con sesión iniciada ya la pone seguridad.py; acá se cubren las
    # secciones privadas también para visitantes (redirecciones, errores).
    if _es_privada(request.path):
        respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


def registrar(app):
    _revisar_secretos(app)
    # Ya hay un límite de tamaño en create_app (3 MB, con su 413 en español);
    # si alguna vez se saca, queda uno de respaldo de 2 MB.
    if not app.config.get("MAX_CONTENT_LENGTH"):
        app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
    app.before_request_funcs.setdefault(None, []).insert(0, _cortar_metodos_raros)
    app.after_request(_headers_extra)
