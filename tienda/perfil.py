"""Función 8: perfil con dirección de envío. A COMPLETAR por Cami (ver PLAN_V1.md).

Ya funciona lo mínimo: ver y editar nombre y dirección.
Reglas: solo se aceptan los campos de la lista blanca (nunca rol ni email).
"""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from .db import get_db
from .seguridad import login_requerido, texto_limpio, usuario_actual

bp = Blueprint("perfil", __name__, url_prefix="/perfil")


@bp.route("/", methods=["GET", "POST"])
@login_requerido
def ver():
    usuario = usuario_actual()
    if request.method == "POST":
        nombre = texto_limpio(request.form.get("nombre"), 80)
        direccion = texto_limpio(request.form.get("direccion"), 200)
        if nombre is None or direccion is None:
            flash("El nombre o la dirección tienen caracteres no permitidos.")
            return redirect(url_for("perfil.ver"))
        db = get_db()
        # Lista blanca: solo nombre y dirección, siempre del usuario logueado.
        db.execute(
            "UPDATE usuarios SET nombre = ?, direccion = ? WHERE id = ?", (nombre, direccion, usuario["id"])
        )
        db.commit()
        flash("Perfil actualizado.")
        return redirect(url_for("perfil.ver"))
    return render_template("perfil/ver.html", usuario=usuario)
