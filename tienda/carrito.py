"""Funciones 4 y 5: carrito y cupón.

Reglas: en el carrito solo se guarda producto y cantidad. El precio y el total
SIEMPRE salen de la base de datos, nunca del navegador.
"""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from .db import get_db
from .seguridad import login_requerido, usuario_actual

bp = Blueprint("carrito", __name__, url_prefix="/carrito")

CANTIDAD_MAXIMA = 20
# Tope de unidades en total (sumando todos los productos) en el carrito y en un pedido.
# Sin esto, un cliente retiene en un solo pedido todo el stock de varios productos.
UNIDADES_MAX_PEDIDO = 20


def leer_cantidad(valor):
    try:
        cantidad = int(valor)
    except (TypeError, ValueError):
        return None
    return cantidad if 1 <= cantidad <= CANTIDAD_MAXIMA else None


def unidades_en_carrito(usuario_id, sin_producto=None):
    """Unidades en el carrito, sin contar `sin_producto` (el que se está cambiando)."""
    fila = get_db().execute(
        "SELECT COALESCE(SUM(cantidad), 0) AS total FROM carrito_items WHERE usuario_id = ? AND producto_id IS NOT ?",
        (usuario_id, sin_producto),
    ).fetchone()
    return fila["total"]


def items_del_carrito(usuario_id):
    return get_db().execute(
        "SELECT p.id, p.nombre, p.precio_centavos, p.stock, c.cantidad, "
        "p.precio_centavos * c.cantidad AS subtotal "
        "FROM carrito_items c JOIN productos p ON p.id = c.producto_id "
        "WHERE c.usuario_id = ? AND p.activo = 1 ORDER BY p.nombre",
        (usuario_id,),
    ).fetchall()


def cupon_valido(codigo, usuario_id):
    """Devuelve el cupón si existe, está activo y esta cuenta no lo usó."""
    if not codigo:
        return None
    return get_db().execute(
        "SELECT id, codigo, porcentaje FROM cupones WHERE codigo = ? AND activo = 1 "
        "AND id NOT IN (SELECT cupon_id FROM cupon_usos WHERE usuario_id = ?)",
        (codigo.strip().upper()[:40], usuario_id),
    ).fetchone()


def calcular_totales(items, cupon):
    subtotal = sum(item["subtotal"] for item in items)
    descuento = subtotal * cupon["porcentaje"] // 100 if cupon else 0
    return subtotal, descuento, max(subtotal - descuento, 0)


@bp.route("/")
@login_requerido
def ver():
    usuario = usuario_actual()
    items = items_del_carrito(usuario["id"])
    cupon = cupon_valido(session.get("cupon"), usuario["id"])
    if session.get("cupon") and cupon is None:
        session.pop("cupon", None)
    subtotal, descuento, total = calcular_totales(items, cupon)
    return render_template(
        "carrito/ver.html", items=items, cupon=cupon, subtotal=subtotal, descuento=descuento, total=total
    )


@bp.route("/agregar", methods=["POST"])
@login_requerido
def agregar():
    usuario = usuario_actual()
    cantidad = leer_cantidad(request.form.get("cantidad", "1"))
    try:
        producto_id = int(request.form.get("producto_id", ""))
    except ValueError:
        producto_id = None
    db = get_db()
    producto = db.execute(
        "SELECT id, stock FROM productos WHERE id = ? AND activo = 1", (producto_id,)
    ).fetchone() if producto_id else None

    if producto is None or cantidad is None:
        flash("Producto o cantidad inválidos.")
        return redirect(url_for("catalogo.inicio"))

    actual = db.execute(
        "SELECT cantidad FROM carrito_items WHERE usuario_id = ? AND producto_id = ?",
        (usuario["id"], producto["id"]),
    ).fetchone()
    nueva = (actual["cantidad"] if actual else 0) + cantidad
    if nueva > min(producto["stock"], CANTIDAD_MAXIMA):
        flash("No hay stock suficiente.")
        return redirect(url_for("catalogo.detalle", producto_id=producto["id"]))
    if unidades_en_carrito(usuario["id"], producto["id"]) + nueva > UNIDADES_MAX_PEDIDO:
        flash(f"El carrito puede tener hasta {UNIDADES_MAX_PEDIDO} unidades en total.")
        return redirect(url_for("carrito.ver"))

    db.execute(
        "INSERT INTO carrito_items (usuario_id, producto_id, cantidad) VALUES (?, ?, ?) "
        "ON CONFLICT(usuario_id, producto_id) DO UPDATE SET cantidad = excluded.cantidad",
        (usuario["id"], producto["id"], nueva),
    )
    db.commit()
    flash("Agregado al carrito.")
    return redirect(url_for("carrito.ver"))


@bp.route("/actualizar/<int:producto_id>", methods=["POST"])
@login_requerido
def actualizar(producto_id):
    usuario = usuario_actual()
    cantidad = leer_cantidad(request.form.get("cantidad"))
    db = get_db()
    producto = db.execute("SELECT stock FROM productos WHERE id = ?", (producto_id,)).fetchone()
    if cantidad is None or producto is None or cantidad > producto["stock"]:
        flash("Cantidad inválida o sin stock.")
    elif unidades_en_carrito(usuario["id"], producto_id) + cantidad > UNIDADES_MAX_PEDIDO:
        flash(f"El carrito puede tener hasta {UNIDADES_MAX_PEDIDO} unidades en total.")
    else:
        # Solo toca el carrito del usuario logueado.
        db.execute(
            "UPDATE carrito_items SET cantidad = ? WHERE usuario_id = ? AND producto_id = ?",
            (cantidad, usuario["id"], producto_id),
        )
        db.commit()
    return redirect(url_for("carrito.ver"))


@bp.route("/quitar/<int:producto_id>", methods=["POST"])
@login_requerido
def quitar(producto_id):
    db = get_db()
    db.execute(
        "DELETE FROM carrito_items WHERE usuario_id = ? AND producto_id = ?",
        (usuario_actual()["id"], producto_id),
    )
    db.commit()
    return redirect(url_for("carrito.ver"))


@bp.route("/cupon", methods=["POST"])
@login_requerido
def aplicar_cupon():
    cupon = cupon_valido(request.form.get("codigo", ""), usuario_actual()["id"])
    if cupon is None:
        session.pop("cupon", None)
        flash("Cupón inválido o ya usado.")
    else:
        # Solo se recuerda el código; el descuento se recalcula en el servidor al pagar.
        session["cupon"] = cupon["codigo"]
        flash(f"Cupón {cupon['codigo']} aplicado: {cupon['porcentaje']} % de descuento.")
    return redirect(url_for("carrito.ver"))


@bp.route("/cupon/quitar", methods=["POST"])
@login_requerido
def quitar_cupon():
    session.pop("cupon", None)
    return redirect(url_for("carrito.ver"))
