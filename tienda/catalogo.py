"""Funciones 2 y 3: catálogo con búsqueda y detalle de producto.

Versión mínima de la base. La completa Persona 2 (ver PLAN_V1.md).
"""

from flask import Blueprint, abort, render_template, request

from .db import get_db

bp = Blueprint("catalogo", __name__)


@bp.route("/")
def inicio():
    busqueda = request.args.get("q", "").strip()[:100]
    db = get_db()
    if busqueda:
        # El texto buscado va como parámetro: no se puede inyectar SQL.
        # Se escapan % y _ para que se busquen como texto común.
        patron = "%" + busqueda.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        productos = db.execute(
            "SELECT id, nombre, precio_centavos, stock, imagen FROM productos "
            "WHERE activo = 1 AND (nombre LIKE ? ESCAPE '\\' OR descripcion LIKE ? ESCAPE '\\') ORDER BY nombre",
            (patron, patron),
        ).fetchall()
    else:
        productos = db.execute(
            "SELECT id, nombre, precio_centavos, stock, imagen FROM productos WHERE activo = 1 ORDER BY nombre"
        ).fetchall()
    return render_template("catalogo/inicio.html", productos=productos, busqueda=busqueda)


@bp.route("/productos/<int:producto_id>")
def detalle(producto_id):
    db = get_db()
    producto = db.execute(
        "SELECT id, nombre, descripcion, precio_centavos, stock, imagen FROM productos WHERE id = ? AND activo = 1",
        (producto_id,),
    ).fetchone()
    if producto is None:
        abort(404)
    resenas = db.execute(
        "SELECT r.texto, r.creado, u.nombre FROM resenas r JOIN usuarios u ON u.id = r.usuario_id "
        "WHERE r.producto_id = ? ORDER BY r.creado DESC",
        (producto_id,),
    ).fetchall()
    return render_template("catalogo/detalle.html", producto=producto, resenas=resenas)
