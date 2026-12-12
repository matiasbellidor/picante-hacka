"""Función 8: perfil con dirección de envío (Cami, ver PLAN_V1.md).

El cliente edita su nombre y su dirección. La dirección se copia al pedido en
el checkout, así que se ve reflejada en "Mis pedidos".

Seguridad:
- Lista blanca: solo se leen `nombre` y `direccion` del formulario. Cualquier
  otro campo (rol, email, id, usuario_id...) se ignora.
- El UPDATE usa siempre el id del usuario de la sesión, nunca uno del formulario.
- texto_limpio rechaza caracteres de control e invisibles; además hay largos
  máximos y la dirección es obligatoria.

También desde el perfil:
- Cambiar la contraseña: pide la actual, exige el mínimo de largo y cierra las
  demás sesiones (una cookie robada deja de servir).
- "Cerrar todas mis sesiones": anula todas las cookies de la cuenta, incluidas
  las copiadas, en cualquier navegador.
"""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .seguridad import (
    CLAVE_MIN,
    anotar_fallo,
    cerrar_sesion,
    demasiados_intentos,
    error_clave,
    iniciar_sesion,
    limpiar_fallos,
    login_requerido,
    texto_limpio,
    usuario_actual,
)

bp = Blueprint("perfil", __name__, url_prefix="/perfil")

NOMBRE_MAX = 80
DIRECCION_MIN = 5
DIRECCION_MAX = 200
NO_PERMITIDOS = "Tiene caracteres no permitidos."
# Intentos de cambio de contraseña con la actual mal: 5 cada 5 minutos por cuenta.
CAMBIO_CLAVE_INTENTOS = 5
CAMBIO_CLAVE_VENTANA = 300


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
        clave_min=CLAVE_MIN,
    ), (400 if errores else 200)


@bp.route("/clave", methods=["POST"])
@login_requerido
def cambiar_clave():
    usuario = usuario_actual()
    contador = f"cambio-clave:{usuario['id']}"
    if demasiados_intentos(contador, maximo=CAMBIO_CLAVE_INTENTOS, ventana=CAMBIO_CLAVE_VENTANA):
        abort(429)

    actual = request.form.get("clave_actual", "")
    nueva = request.form.get("clave_nueva", "")
    db = get_db()
    fila = db.execute("SELECT password_hash FROM usuarios WHERE id = ?", (usuario["id"],)).fetchone()

    if not check_password_hash(fila["password_hash"], actual):
        anotar_fallo(contador)
        flash("La contraseña actual no es correcta.")
    elif error_clave(nueva):
        flash(error_clave(nueva))
    else:
        limpiar_fallos(contador)
        # Contraseña nueva y ver_sesion + 1: las demás sesiones abiertas se cierran.
        db.execute(
            "UPDATE usuarios SET password_hash = ?, ver_sesion = ver_sesion + 1 WHERE id = ?",
            (generate_password_hash(nueva), usuario["id"]),
        )
        db.commit()
        # Este navegador sigue adentro con una sesión nueva.
        iniciar_sesion(usuario["id"])
        flash("Contraseña cambiada. Cerramos tu sesión en los demás dispositivos.")
    return redirect(url_for("perfil.ver"))


@bp.route("/cerrar-sesiones", methods=["POST"])
@login_requerido
def cerrar_sesiones():
    # Sube ver_sesion: todas las cookies de esta cuenta (esta, otros navegadores y
    # cualquier copia robada) dejan de servir al mismo tiempo.
    cerrar_sesion()
    flash("Cerramos todas tus sesiones, también en otros dispositivos. Volvé a entrar.")
    return redirect(url_for("auth.login"))
