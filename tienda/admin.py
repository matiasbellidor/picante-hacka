"""Función 10: panel de administración. A COMPLETAR por Persona 3 (ver PLAN_V1.md).

Ya está protegido: TODAS las rutas usan @admin_requerido (el rol se revisa en el servidor).
Falta: alta, edición y borrado de productos con imagen, y cambiar precios.

Reglas para las imágenes:
- Solo jpg, png o webp (revisar extensión Y contenido).
- Nombre nuevo al azar (secrets.token_hex), nunca el nombre que manda el usuario.
- Guardar en current_app.config["CARPETA_SUBIDAS"]. El tamaño máximo ya está limitado a 3 MB.
"""

from flask import Blueprint, render_template

from .db import get_db
from .seguridad import admin_requerido

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@admin_requerido
def panel():
    db = get_db()
    productos = db.execute(
        "SELECT id, nombre, precio_centavos, stock, activo FROM productos ORDER BY id"
    ).fetchall()
    pedidos = db.execute(
        "SELECT p.id, p.estado, p.total, p.creado, u.email FROM pedidos p "
        "JOIN usuarios u ON u.id = p.usuario_id ORDER BY p.id DESC"
    ).fetchall()
    return render_template("admin/panel.html", productos=productos, pedidos=pedidos)
