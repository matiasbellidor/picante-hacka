"""Funciones 6 y 7: checkout con pago y mis pedidos.

- El pedido se crea con precios de la base, nunca del navegador.
- La orden pasa a "pagada" SOLO cuando llega un aviso de la pasarela con firma
  válida y el monto coincide. La página de "gracias" no cambia nada.
- Cada cliente ve solo sus pedidos: WHERE id = ? AND usuario_id = ?.
"""

import hashlib
import hmac
import json

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for

from .carrito import calcular_totales, cupon_valido, items_del_carrito
from .db import get_db
from .seguridad import login_requerido, usuario_actual

bp = Blueprint("pedidos", __name__, url_prefix="/pedidos")


@bp.route("/")
@login_requerido
def mis_pedidos():
    pedidos = get_db().execute(
        "SELECT id, estado, total, creado FROM pedidos WHERE usuario_id = ? ORDER BY id DESC",
        (usuario_actual()["id"],),
    ).fetchall()
    return render_template("pedidos/lista.html", pedidos=pedidos)


def pedido_propio(pedido_id):
    """Busca el pedido SOLO entre los del usuario logueado. Si no es suyo: 404."""
    pedido = get_db().execute(
        "SELECT * FROM pedidos WHERE id = ? AND usuario_id = ?", (pedido_id, usuario_actual()["id"])
    ).fetchone()
    if pedido is None:
        abort(404)
    return pedido


@bp.route("/<int:pedido_id>")
@login_requerido
def detalle(pedido_id):
    pedido = pedido_propio(pedido_id)
    items = get_db().execute(
        "SELECT nombre, precio_unitario, cantidad FROM pedido_items WHERE pedido_id = ?", (pedido_id,)
    ).fetchall()
    return render_template("pedidos/detalle.html", pedido=pedido, items=items)


@bp.route("/checkout", methods=["POST"])
@login_requerido
def checkout():
    usuario = usuario_actual()
    db = get_db()
    items = items_del_carrito(usuario["id"])
    if not items:
        flash("El carrito está vacío.")
        return redirect(url_for("carrito.ver"))

    cupon = cupon_valido(session.get("cupon"), usuario["id"])
    subtotal, descuento, total = calcular_totales(items, cupon)
    if total <= 0:
        flash("El total no es válido.")
        return redirect(url_for("carrito.ver"))

    try:
        db.execute("BEGIN IMMEDIATE")
        # Descontar stock solo si alcanza (evita vender de más con pedidos simultáneos).
        for item in items:
            cambio = db.execute(
                "UPDATE productos SET stock = stock - ? WHERE id = ? AND stock >= ?",
                (item["cantidad"], item["id"], item["cantidad"]),
            )
            if cambio.rowcount != 1:
                raise ValueError(f"Sin stock: {item['nombre']}")

        cursor = db.execute(
            "INSERT INTO pedidos (usuario_id, subtotal, descuento, total, cupon_id, direccion_envio) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (usuario["id"], subtotal, descuento, total, cupon["id"] if cupon else None, usuario["direccion"]),
        )
        pedido_id = cursor.lastrowid
        db.executemany(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad) VALUES (?, ?, ?, ?, ?)",
            [(pedido_id, i["id"], i["nombre"], i["precio_centavos"], i["cantidad"]) for i in items],
        )
        if cupon:
            # UNIQUE(usuario_id, cupon_id): si ya se usó, falla y se deshace todo.
            db.execute(
                "INSERT INTO cupon_usos (usuario_id, cupon_id, pedido_id) VALUES (?, ?, ?)",
                (usuario["id"], cupon["id"], pedido_id),
            )
        db.execute("DELETE FROM carrito_items WHERE usuario_id = ?", (usuario["id"],))
        db.commit()
    except (ValueError, db.IntegrityError) as error:
        db.rollback()
        flash(str(error) if isinstance(error, ValueError) else "El cupón ya fue usado.")
        return redirect(url_for("carrito.ver"))

    session.pop("cupon", None)
    return redirect(url_for("pedidos.pagar", pedido_id=pedido_id))


@bp.route("/<int:pedido_id>/pagar")
@login_requerido
def pagar(pedido_id):
    pedido = pedido_propio(pedido_id)
    if pedido["estado"] != "pendiente":
        return redirect(url_for("pedidos.detalle", pedido_id=pedido_id))
    return render_template("pedidos/pagar.html", pedido=pedido, simulado=current_app.config["PAGO_SIMULADO"])


# --- Pasarela -----------------------------------------------------------------

def firmar(cuerpo: bytes) -> str:
    return hmac.new(current_app.config["PAGO_SECRETO"].encode(), cuerpo, hashlib.sha256).hexdigest()


def procesar_aviso_pago(cuerpo: bytes, firma: str) -> bool:
    """Marca la orden como pagada solo si la firma es válida y el monto coincide."""
    if not firma or not hmac.compare_digest(firmar(cuerpo), firma):
        return False
    try:
        datos = json.loads(cuerpo)
        pedido_id, monto, estado = int(datos["pedido_id"]), int(datos["monto"]), datos["estado"]
    except (ValueError, KeyError, TypeError):
        return False
    if estado != "aprobado":
        return False
    db = get_db()
    # Solo pasa de pendiente a pagada, y solo si el monto es exactamente el total.
    cambio = db.execute(
        "UPDATE pedidos SET estado = 'pagada', pagado = CURRENT_TIMESTAMP "
        "WHERE id = ? AND estado = 'pendiente' AND total = ?",
        (pedido_id, monto),
    )
    db.commit()
    return cambio.rowcount == 1


@bp.route("/webhook-pago", methods=["POST"])
def webhook_pago():
    """Aviso de la pasarela. Sin CSRF (viene de afuera), validado con firma HMAC."""
    if not procesar_aviso_pago(request.get_data(), request.headers.get("X-Firma", "")):
        abort(400)
    return {"ok": True}


@bp.route("/<int:pedido_id>/pagar-simulado", methods=["POST"])
@login_requerido
def pagar_simulado(pedido_id):
    """Pasarela SIMULADA: arma el aviso firmado como lo haría la pasarela real.

    Se apaga con PAGO_SIMULADO=0 cuando esté la pasarela definida.
    """
    if not current_app.config["PAGO_SIMULADO"]:
        abort(404)
    pedido = pedido_propio(pedido_id)
    cuerpo = json.dumps({"pedido_id": pedido["id"], "monto": pedido["total"], "estado": "aprobado"}).encode()
    if procesar_aviso_pago(cuerpo, firmar(cuerpo)):
        flash("Pago confirmado por el servidor.")
    else:
        flash("No se pudo confirmar el pago.")
    return redirect(url_for("pedidos.detalle", pedido_id=pedido_id))
