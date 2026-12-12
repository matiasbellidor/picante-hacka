"""Tienda segura: punto de entrada de la app Flask."""

import os
import secrets

from flask import Flask, render_template


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    clave = os.environ.get("SECRET_KEY")
    if not clave:
        # Sin SECRET_KEY se genera una al azar: las sesiones se pierden al reiniciar.
        clave = secrets.token_hex(32)
        print("AVISO: falta SECRET_KEY, se usa una clave temporal.")

    app.config.update(
        SECRET_KEY=clave,
        DATABASE=os.environ.get("DATABASE", os.path.join(app.instance_path, "tienda.db")),
        # Cookie de sesión: no accesible por JavaScript y no se manda desde otros sitios.
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # En producción (HTTPS) poner COOKIE_SEGURA=1.
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SEGURA") == "1",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        MAX_CONTENT_LENGTH=3 * 1024 * 1024,  # 3 MB máximo por pedido (imágenes incluidas)
        CARPETA_SUBIDAS=os.path.join(app.root_path, "static", "subidas"),
        # Secreto compartido con la pasarela para firmar los avisos de pago.
        PAGO_SECRETO=os.environ.get("PAGO_SECRETO") or secrets.token_hex(32),
        # Pasarela simulada: solo hasta tener la pasarela real definida.
        PAGO_SIMULADO=os.environ.get("PAGO_SIMULADO", "1") == "1",
    )

    from . import db, registro, seguridad

    db.init_app(app)
    seguridad.init_app(app)
    registro.init_app(app)

    from . import admin, auth, carrito, catalogo, pedidos, perfil, resenas

    for modulo in (auth, catalogo, carrito, pedidos, perfil, resenas, admin):
        app.register_blueprint(modulo.bp)

    @app.template_filter("plata")
    def plata(centavos):
        return f"$ {centavos / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    # Errores genéricos: nunca mostrar detalles internos.
    @app.errorhandler(404)
    def no_encontrado(_e):
        return render_template("error.html", titulo="No encontrado", mensaje="La página no existe."), 404

    @app.errorhandler(403)
    def prohibido(_e):
        return render_template("error.html", titulo="Sin permiso", mensaje="No podés ver esta página."), 403

    @app.errorhandler(413)
    def muy_grande(_e):
        return render_template("error.html", titulo="Archivo muy grande", mensaje="El máximo es 3 MB."), 413

    @app.errorhandler(429)
    def demasiados(_e):
        return render_template("error.html", titulo="Demasiados intentos", mensaje="Esperá unos minutos."), 429

    @app.errorhandler(500)
    def error_interno(_e):
        return render_template("error.html", titulo="Error", mensaje="Algo salió mal. Probá de nuevo."), 500

    return app
