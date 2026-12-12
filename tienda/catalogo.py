"""Funciones 2 y 3: catálogo con búsqueda, filtros y detalle de producto (Matías, ver PLAN_V1.md)."""

import re

from flask import Blueprint, abort, render_template, request

from .db import get_db
from .seguridad import usuario_actual

bp = Blueprint("catalogo", __name__)

# Búsqueda sin distinguir acentos: "cafe" tiene que encontrar "Café".
# SQLite no tiene una función para esto, así que se arma a mano con REPLACE
# encadenados (solo las letras del español) y se aplica igual a la columna y
# al texto buscado, antes del LIKE.
_PARES_ACENTOS = str.maketrans("áéíóúÁÉÍÓÚñÑüÜ", "aeiouAEIOUnNuU")


def _sin_acentos(texto):
    return texto.translate(_PARES_ACENTOS)


def _columna_sin_acentos(columna):
    """SQL: la columna con los acentos del español reemplazados por su letra simple."""
    expresion = columna
    for conacento, sinacento in _PARES_ACENTOS.items():
        expresion = f"REPLACE({expresion}, '{chr(conacento)}', '{chr(sinacento)}')"
    return expresion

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

# Lista blanca de órdenes: clave que manda el usuario -> (texto visible, SQL fijo).
ORDENES = {
    "nombre": ("Nombre (A-Z)", "nombre COLLATE NOCASE ASC, id ASC"),
    "precio_asc": ("Precio: menor a mayor", "precio_centavos ASC, id ASC"),
    "precio_desc": ("Precio: mayor a menor", "precio_centavos DESC, id ASC"),
}
ORDEN_POR_DEFECTO = "nombre"

# Precio en pesos: solo dígitos, con hasta 2 decimales (punto o coma). Máximo 9 dígitos enteros.
PRECIO_VALIDO = re.compile(r"^\d{1,9}(?:[.,]\d{1,2})?$", re.ASCII)


def _precio_en_centavos(texto):
    """Convierte '1500' o '1500,50' a centavos. Si no es un número válido >= 0, devuelve None."""
    texto = (texto or "").strip()
    if not PRECIO_VALIDO.match(texto):
        return None
    enteros, _, decimales = texto.replace(",", ".").partition(".")
    return int(enteros) * 100 + int(decimales.ljust(2, "0") or 0)


def _centavos_a_texto(centavos):
    """Para volver a mostrar el filtro en el formulario: 150050 -> '1500.50'."""
    if centavos is None:
        return ""
    pesos, resto = divmod(centavos, 100)
    return str(pesos) if resto == 0 else f"{pesos}.{resto:02d}"


@bp.route("/")
def inicio():
    busqueda = request.args.get("q", "").strip()[:100]
    minimo = _precio_en_centavos(request.args.get("min", "")[:20])
    maximo = _precio_en_centavos(request.args.get("max", "")[:20])
    orden = request.args.get("orden", ORDEN_POR_DEFECTO)
    if orden not in ORDENES:
        orden = ORDEN_POR_DEFECTO

    condiciones = ["activo = 1"]
    parametros = []
    if busqueda:
        # Se escapan % y _ para que se busquen como texto común, y se le sacan los
        # acentos a lo buscado para que coincida igual con o sin tilde.
        sin_acentos = _sin_acentos(busqueda)
        patron = "%" + sin_acentos.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        condiciones.append(
            f"({_columna_sin_acentos('nombre')} LIKE ? ESCAPE '\\' "
            f"OR {_columna_sin_acentos('descripcion')} LIKE ? ESCAPE '\\')"
        )
        parametros += [patron, patron]
    if minimo is not None:
        condiciones.append("precio_centavos >= ?")
        parametros.append(minimo)
    if maximo is not None:
        condiciones.append("precio_centavos <= ?")
        parametros.append(maximo)

    # Las condiciones y el orden son textos fijos del código; los valores van como ?.
    sql = (
        "SELECT id, nombre, precio_centavos, stock, imagen FROM productos WHERE "
        + " AND ".join(condiciones)
        + " ORDER BY "
        + ORDENES[orden][1]
    )
    productos = get_db().execute(sql, parametros).fetchall()

    return render_template(
        "catalogo/inicio.html",
        productos=productos,
        busqueda=busqueda,
        # Se muestran los valores ya validados (no el texto crudo del usuario).
        minimo=_centavos_a_texto(minimo),
        maximo=_centavos_a_texto(maximo),
        orden=orden,
        ordenes=[(clave, texto) for clave, (texto, _sql) in ORDENES.items()],
        hay_filtros=bool(busqueda) or minimo is not None or maximo is not None,
    )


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
        "SELECT r.id, r.usuario_id, r.texto, r.creado, u.nombre FROM resenas r "
        "JOIN usuarios u ON u.id = r.usuario_id "
        "WHERE r.producto_id = ? ORDER BY r.creado DESC, r.id DESC",
        (producto_id,),
    ).fetchall()
    usuario = usuario_actual()
    ya_reseno = usuario is not None and any(r["usuario_id"] == usuario["id"] for r in resenas)
    return render_template(
        "catalogo/detalle.html",
        producto=producto,
        resenas=resenas,
        usuario_id=usuario["id"] if usuario else None,
        ya_reseno=ya_reseno,
    )
