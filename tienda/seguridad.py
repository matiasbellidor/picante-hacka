"""Piezas de seguridad compartidas: sesión, permisos, CSRF, límite de intentos y headers."""

import hmac
import secrets
import time
from collections import defaultdict, deque
from functools import wraps

from flask import abort, g, redirect, request, session, url_for
from markupsafe import Markup, escape

from .db import get_db

# Rutas que reciben POST desde afuera (la pasarela) y se validan con firma, no con CSRF.
RUTAS_SIN_CSRF = {"pedidos.webhook_pago"}


def usuario_actual():
    if "usuario" not in g:
        g.usuario = None
        uid = session.get("usuario_id")
        if uid is not None:
            g.usuario = get_db().execute(
                "SELECT id, email, rol, nombre, direccion FROM usuarios WHERE id = ?", (uid,)
            ).fetchone()
            if g.usuario is None:
                session.clear()
    return g.usuario


def login_requerido(vista):
    @wraps(vista)
    def envuelta(*args, **kwargs):
        if usuario_actual() is None:
            return redirect(url_for("auth.login", siguiente=request.path))
        return vista(*args, **kwargs)

    return envuelta


def admin_requerido(vista):
    """El rol se revisa en el servidor en cada pedido, no solo escondiendo el botón."""

    @wraps(vista)
    def envuelta(*args, **kwargs):
        usuario = usuario_actual()
        if usuario is None:
            return redirect(url_for("auth.login", siguiente=request.path))
        if usuario["rol"] != "admin":
            abort(403)
        return vista(*args, **kwargs)

    return envuelta


def iniciar_sesion(usuario_id):
    # Sesión nueva al entrar: evita reutilizar una sesión anterior.
    session.clear()
    session.permanent = True
    session["usuario_id"] = usuario_id
    session["csrf"] = secrets.token_urlsafe(32)


# --- CSRF -------------------------------------------------------------------

def _token_csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def csrf_input():
    return Markup(f'<input type="hidden" name="csrf" value="{escape(_token_csrf())}">')


def _revisar_csrf():
    if request.method != "POST" or request.endpoint in RUTAS_SIN_CSRF:
        return
    enviado = request.form.get("csrf", "")
    esperado = session.get("csrf", "")
    if not esperado or not hmac.compare_digest(enviado, esperado):
        abort(400)


# --- Límite de intentos -----------------------------------------------------

_intentos = defaultdict(deque)


def demasiados_intentos(clave, maximo=5, ventana=300):
    """True si `clave` tuvo `maximo` fallos en los últimos `ventana` segundos."""
    ahora = time.time()
    cola = _intentos[clave]
    while cola and ahora - cola[0] > ventana:
        cola.popleft()
    return len(cola) >= maximo


def anotar_fallo(clave):
    _intentos[clave].append(time.time())


def limpiar_fallos(clave):
    _intentos.pop(clave, None)


# --- Headers de seguridad ---------------------------------------------------

def _headers(respuesta):
    respuesta.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "frame-ancestors 'none'; form-action 'self'; base-uri 'self'"
    )
    respuesta.headers["X-Frame-Options"] = "DENY"
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["Referrer-Policy"] = "same-origin"
    if request.is_secure:
        respuesta.headers["Strict-Transport-Security"] = "max-age=31536000"
    # Las páginas con datos personales no se guardan en caché.
    if session.get("usuario_id"):
        respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


def init_app(app):
    app.before_request(_revisar_csrf)
    app.after_request(_headers)
    app.jinja_env.globals["csrf_input"] = csrf_input
    app.jinja_env.globals["usuario_actual"] = usuario_actual
