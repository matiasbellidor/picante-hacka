"""Funciones 2 y 3: catálogo con búsqueda y detalle de producto (Matías, ver PLAN_V1.md)."""

from flask import Blueprint, abort, render_template, request

from .db import get_db

bp = Blueprint("catalogo", __name__)

# Imagen real por producto (función 2/3: cargar los 10 productos con imagen).
# Solo se asigna si el producto todavía tiene el placeholder genérico, así no
# pisa imágenes que un admin ya haya subido desde el panel.
IMAGENES_PRODUCTOS = {
    "Yerba Mate 1 kg": "img/productos/yerba.svg",
    "Mate de calabaza": "img/productos/mate.svg",
    "Bombilla de alpaca": "img/productos/bombilla.svg",
    "Termo 1 L": "img/productos/termo.svg",
    "Dulce de leche 400 g": "img/productos/dulce-de-leche.svg",
    "Alfajores x6": "img/productos/alfajores.svg",
    "Café molido 500 g": "img/productos/cafe.svg",
    "Taza de cerámica": "img/productos/taza.svg",
    "Galletitas de avena": "img/productos/galletitas.svg",
    "Miel pura 500 g": "img/productos/miel.svg",
}


def _asignar_imagenes(estado):
    with estado.app.app_context():
        db = get_db()
        for nombre, archivo in IMAGENES_PRODUCTOS.items():
            db.execute(
                "UPDATE productos SET imagen = ? WHERE nombre = ? AND imagen = 'img/producto.svg'",
                (archivo, nombre),
            )
        db.commit()


bp.record_once(_asignar_imagenes)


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
