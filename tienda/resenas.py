"""Función 9: reseñas (Matías, ver PLAN_V1.md).

Un cliente logueado publica texto libre, visible para cualquier visitante en el
detalle del producto. Reglas: texto escapado en la plantilla (nunca |safe),
largo máximo (1 a 1000 caracteres, también chequeado en la base) y solo
usuarios logueados pueden publicar. Una reseña por usuario y
producto; cada uno puede borrar solo la suya.
"""

from flask import Blueprint, abort, flash, redirect, request, url_for

from .db import get_db
from .seguridad import login_requerido, texto_limpio, usuario_actual

bp = Blueprint("resenas", __name__, url_prefix="/resenas")

LARGO_MAXIMO = 1000


@bp.route("/<int:producto_id>", methods=["POST"])
@login_requerido
def publicar(producto_id):
    # Varias líneas permitidas; caracteres de control o invisibles, no.
    texto = texto_limpio(request.form.get("texto"), multilinea=True)
    usuario_id = usuario_actual()["id"]
    db = get_db()
    if db.execute("SELECT 1 FROM productos WHERE id = ? AND activo = 1", (producto_id,)).fetchone() is None:
        abort(404)

    if texto is None:
        # Caracteres de control (ej. el nulo, que SQLite corta) o que dan vuelta el texto.
        flash("La reseña tiene caracteres no permitidos.")
    elif not 1 <= len(texto) <= LARGO_MAXIMO:
        flash(f"La reseña debe tener entre 1 y {LARGO_MAXIMO} caracteres.")
    elif db.execute(
        "SELECT 1 FROM resenas WHERE producto_id = ? AND usuario_id = ?", (producto_id, usuario_id)
    ).fetchone() is not None:
        flash("Ya publicaste una reseña de este producto. Si querés cambiarla, borrala y escribí otra.")
    elif db.execute(
        "SELECT 1 FROM pedidos p JOIN pedido_items pi ON pi.pedido_id = p.id "
        "WHERE p.usuario_id = ? AND p.estado = 'pagada' AND pi.producto_id = ?",
        (usuario_id, producto_id),
    ).fetchone() is None:
        flash("Para reseñar este producto primero tenés que comprarlo y pagarlo.")
    else:
        try:
            db.execute(
                "INSERT INTO resenas (producto_id, usuario_id, texto) VALUES (?, ?, ?)",
                (producto_id, usuario_id, texto),
            )
            db.commit()
            flash("Reseña publicada.")
        except db.IntegrityError:
            # Dos envíos a la vez: el índice UNIQUE(usuario_id, producto_id) frena el segundo.
            db.rollback()
            flash("Ya publicaste una reseña de este producto. Si querés cambiarla, borrala y escribí otra.")
    return redirect(url_for("catalogo.detalle", producto_id=producto_id))


@bp.route("/borrar/<int:resena_id>", methods=["POST"])
@login_requerido
def borrar(resena_id):
    usuario_id = usuario_actual()["id"]
    db = get_db()
    # Se busca la reseña SOLO entre las del usuario: si es de otro, es como si no existiera.
    resena = db.execute(
        "SELECT producto_id FROM resenas WHERE id = ? AND usuario_id = ?", (resena_id, usuario_id)
    ).fetchone()
    if resena is None:
        abort(404)
    db.execute("DELETE FROM resenas WHERE id = ? AND usuario_id = ?", (resena_id, usuario_id))
    db.commit()
    flash("Reseña borrada.")
    return redirect(url_for("catalogo.detalle", producto_id=resena["producto_id"]))
