"""Función 1: registro, login y logout."""

import re
from urllib.parse import urlsplit

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .seguridad import anotar_fallo, demasiados_intentos, iniciar_sesion, limpiar_fallos

bp = Blueprint("auth", __name__)

EMAIL_VALIDO = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
# Hash falso para que el login tarde lo mismo exista o no el email.
HASH_FALSO = generate_password_hash("contraseña-que-no-existe")


def _destino_seguro(destino):
    """Solo redirige a rutas internas (evita redirecciones a otros sitios)."""
    # Rechaza espacios y caracteres de control: el navegador los borra y
    # "/\t/evil.com" termina siendo "//evil.com" (otro sitio).
    if (
        destino
        and destino.isprintable()
        and not any(c.isspace() for c in destino)
        and destino.startswith("/")
        and not destino.startswith("//")
        and "\\" not in destino
    ):
        partes = urlsplit(destino)
        if not partes.scheme and not partes.netloc:
            return destino
    return url_for("catalogo.inicio")


@bp.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        clave = request.form.get("clave", "")
        nombre = request.form.get("nombre", "").strip()[:80]

        if not EMAIL_VALIDO.match(email):
            flash("El email no es válido.")
        elif len(clave) < 8 or len(clave) > 128:
            flash("La contraseña debe tener entre 8 y 128 caracteres.")
        else:
            db = get_db()
            try:
                # El rol siempre es 'cliente': no se toma del formulario.
                cursor = db.execute(
                    "INSERT INTO usuarios (email, password_hash, nombre) VALUES (?, ?, ?)",
                    (email, generate_password_hash(clave), nombre),
                )
                db.commit()
            except db.IntegrityError:
                flash("No se pudo crear la cuenta con ese email.")
            else:
                iniciar_sesion(cursor.lastrowid)
                flash("Cuenta creada.")
                return redirect(url_for("catalogo.inicio"))
    return render_template("auth/registro.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        clave = request.form.get("clave", "")
        clave_ip = f"ip:{request.remote_addr}"
        clave_cuenta = f"cuenta:{email}"

        if demasiados_intentos(clave_ip, maximo=20) or demasiados_intentos(clave_cuenta):
            abort(429)

        usuario = get_db().execute(
            "SELECT id, password_hash FROM usuarios WHERE email = ?", (email,)
        ).fetchone()
        hash_guardado = usuario["password_hash"] if usuario else HASH_FALSO

        if usuario and check_password_hash(hash_guardado, clave):
            limpiar_fallos(clave_cuenta)
            iniciar_sesion(usuario["id"])
            return redirect(_destino_seguro(request.args.get("siguiente")))

        if not usuario:
            check_password_hash(hash_guardado, clave)
        anotar_fallo(clave_ip)
        anotar_fallo(clave_cuenta)
        # El mismo mensaje si falla el email o la contraseña.
        flash("Email o contraseña incorrectos.")
    return render_template("auth/login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Sesión cerrada.")
    return redirect(url_for("catalogo.inicio"))
