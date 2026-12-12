"""Función 8: perfil con dirección de envío (Cami, ver PLAN_V1.md).

El cliente edita su nombre y su dirección. La dirección se copia al pedido en
el checkout, así que se ve reflejada en "Mis pedidos".

Seguridad:
- Lista blanca: solo se leen `nombre` y `direccion` del formulario. Cualquier
  otro campo (rol, email, id, usuario_id...) se ignora.
- El UPDATE usa siempre el id del usuario de la sesión, nunca uno del formulario.
- texto_limpio rechaza caracteres de control e invisibles; además hay largos
  máximos y la dirección es obligatoria.
"""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from .db import get_db
from .seguridad import login_requerido, texto_limpio, usuario_actual

bp = Blueprint("perfil", __name__, url_prefix="/perfil")

NOMBRE_MAX = 80
DIRECCION_MIN = 5
DIRECCION_MAX = 200
NO_PERMITIDOS = "Tiene caracteres no permitidos."


def validar(nombre, direccion):
    """Devuelve un diccionario {campo: mensaje} con los errores. Vacío = todo bien."""
    errores = {}
    if nombre is None:
        errores["nombre"] = NO_PERMITIDOS
    elif len(nombre) > NOMBRE_MAX:
        errores["nombre"] = f"El nombre puede tener hasta {NOMBRE_MAX} caracteres."
    if direccion is None:
        errores["direccion"] = NO_PERMITIDOS
    elif not direccion:
        errores["direccion"] = "Escribí la dirección a la que mandamos tus pedidos."
    elif len(direccion) < DIRECCION_MIN:
        errores["direccion"] = "La dirección es muy corta. Incluí calle, número y ciudad."
    elif len(direccion) > DIRECCION_MAX:
        errores["direccion"] = f"La dirección puede tener hasta {DIRECCION_MAX} caracteres."
    return errores


@bp.route("/", methods=["GET", "POST"])
@login_requerido
def ver():
    usuario = usuario_actual()
    db = get_db()
    errores = {}
    datos = {"nombre": usuario["nombre"], "direccion": usuario["direccion"]}

    if request.method == "POST":
        # Lista blanca: SOLO estos dos campos. Nada más del formulario se usa.
        nombre = texto_limpio(request.form.get("nombre"))
        direccion = texto_limpio(request.form.get("direccion"))
        errores = validar(nombre, direccion)
        if not errores:
            db.execute(
                "UPDATE usuarios SET nombre = ?, direccion = ? WHERE id = ?",
                (nombre, direccion, usuario["id"]),
            )
            db.commit()
            flash("Perfil guardado. Tus próximos pedidos se envían a esta dirección.")
            return redirect(url_for("perfil.ver"))
        # Se vuelve a mostrar lo que escribió, salvo lo que tenía caracteres no permitidos.
        datos = {
            "nombre": nombre if nombre is not None else "",
            "direccion": direccion if direccion is not None else "",
        }

    # Últimos pedidos, para que el cliente vea a qué dirección salió cada uno.
    ultimos = db.execute(
        "SELECT id, estado, direccion_envio, creado FROM pedidos WHERE usuario_id = ? ORDER BY id DESC LIMIT 5",
        (usuario["id"],),
    ).fetchall()
    return render_template(
        "perfil/ver.html",
        usuario=usuario,
        datos=datos,
        errores=errores,
        ultimos=ultimos,
        nombre_max=NOMBRE_MAX,
        direccion_max=DIRECCION_MAX,
    ), (400 if errores else 200)
