"""Función 8: perfil con dirección de envío. A COMPLETAR por Persona 3 (ver PLAN_V1.md).

Ya funciona lo mínimo: ver y editar nombre y dirección.
Reglas: solo se aceptan los campos de la lista blanca (nunca rol ni email).
"""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from .db import get_db
from .seguridad import login_requerido, usuario_actual

bp = Blueprint("perfil", __name__, url_prefix="/perfil")


@bp.route("/", methods=["GET", "POST"])
@login_requerido
def ver():
    usuario = usuario_actual()
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()[:80]
        direccion = request.form.get("direccion", "").strip()[:200]
        db = get_db()
        # Lista blanca: solo nombre y dirección, siempre del usuario logueado.
        db.execute(
            "UPDATE usuarios SET nombre = ?, direccion = ? WHERE id = ?", (nombre, direccion, usuario["id"])
        )
        db.commit()
        flash("Perfil actualizado.")
        return redirect(url_for("perfil.ver"))
    return render_template("perfil/ver.html", usuario=usuario)
