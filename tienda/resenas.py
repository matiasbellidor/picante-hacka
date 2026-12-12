"""Función 9: reseñas (Matías, ver PLAN_V1.md).

Un cliente logueado publica texto libre, visible para cualquier visitante en el
detalle del producto. Reglas: texto escapado en la plantilla (nunca |safe),
largo máximo (1 a 1000 caracteres, también chequeado en la base) y solo
usuarios logueados pueden publicar.
"""

from flask import Blueprint, abort, flash, redirect, request, url_for

from .db import get_db
from .seguridad import login_requerido, usuario_actual

bp = Blueprint("resenas", __name__, url_prefix="/resenas")


@bp.route("/<int:producto_id>", methods=["POST"])
@login_requerido
def publicar(producto_id):
    texto = request.form.get("texto", "").strip()
    db = get_db()
    if db.execute("SELECT 1 FROM productos WHERE id = ? AND activo = 1", (producto_id,)).fetchone() is None:
        abort(404)
    if not 1 <= len(texto) <= 1000:
        flash("La reseña debe tener entre 1 y 1000 caracteres.")
    else:
        db.execute(
            "INSERT INTO resenas (producto_id, usuario_id, texto) VALUES (?, ?, ?)",
            (producto_id, usuario_actual()["id"], texto),
        )
        db.commit()
        flash("Reseña publicada.")
    return redirect(url_for("catalogo.detalle", producto_id=producto_id))
