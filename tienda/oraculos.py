"""Oráculos: revisan que la base de la tienda nunca quede en un estado imposible.

Cada oráculo lee la base (sin cambiar nada) y devuelve la lista de violaciones.
Una base sana devuelve una lista vacía, sin importar qué haya hecho un atacante.

  a) total del pedido == suma(precio_unitario * cantidad) - descuento del cupón
  b) stock nunca negativo
  c) conservación del stock (ver más abajo)
  d) cada cupón usado como mucho 1 vez por usuario
  e) ningún pedido "pagada" sin pasar por el flujo de pago permitido
  f) un pedido cancelado devolvió su stock (y liberó su cupón)
  g) precios y totales > 0 y enteros en centavos
  h) ningún usuario con rol distinto de cliente/admin
  i) a lo sumo 1 pedido pendiente por cliente

Conservación del stock (c). La base no guarda el stock inicial, así que se usa una
cantidad que NO cambia con ninguna acción de un cliente:

    conservado(producto) = stock actual + unidades en pedidos no cancelados

Comprar baja el stock y suma un pedido; cancelar devuelve el stock y cancela el
pedido: en los dos casos `conservado` queda igual. Solo cambia cuando un admin
crea o edita un producto. La referencia sale de (en este orden):
  1. una foto (`foto_stock`) sacada antes, por ejemplo al arrancar la tienda;
  2. la última alta/edición del producto que quedó en el registro de peticiones;
  3. el stock de ejemplo con el que arranca la base (PRODUCTOS_INICIALES).
Si no hay ninguna, el producto se informa como "no verificable" (no es violación).

Pago (e). La base no guarda los avisos de pago, así que se revisa lo que sí existe:
un pedido "pagada" tiene hora de pago (posterior a su creación), dirección de envío
(pasó por el checkout) e items. Si se da el registro de peticiones, además cada
pedido pagado tiene que tener un pago simulado del dueño (POST /pedidos/<id>/pagar-simulado
con 302) o un aviso firmado aceptado (POST /pedidos/webhook-pago con 200).
"""

import json
import os
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

import click

from .db import PRODUCTOS_INICIALES

ROLES_VALIDOS = ("cliente", "admin")
ESTADOS_VALIDOS = ("pendiente", "pagada", "cancelada")

EDITAR = re.compile(r"^/admin/productos/(\d+)/editar$")
PAGO_SIMULADO = re.compile(r"^/pedidos/(\d+)/pagar-simulado$")


class Violacion(tuple):
    """(oráculo, mensaje). Ej.: ('a', 'pedido 3: total 100 != esperado 90')."""

    def __new__(cls, oraculo, mensaje):
        return super().__new__(cls, (oraculo, mensaje))

    oraculo = property(lambda self: self[0])
    mensaje = property(lambda self: self[1])

    def __str__(self):
        return f"[{self.oraculo}] {self.mensaje}"


def abrir_solo_lectura(ruta):
    """Abre la base SOLO para leer: los oráculos nunca la modifican."""
    if not os.path.isfile(ruta):
        raise FileNotFoundError(ruta)
    conexion = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    conexion.row_factory = sqlite3.Row
    return conexion


def _filas(db, sql, parametros=()):
    db.row_factory = sqlite3.Row
    return db.execute(sql, parametros).fetchall()


def _es_entero(valor):
    return isinstance(valor, int) and not isinstance(valor, bool)


def _unidades_vivas(db):
    """producto_id -> unidades en pedidos no cancelados."""
    return {
        fila["producto_id"]: fila["unidades"]
        for fila in _filas(
            db,
            "SELECT i.producto_id, SUM(i.cantidad) AS unidades FROM pedido_items i "
            "JOIN pedidos p ON p.id = i.pedido_id WHERE p.estado != 'cancelada' GROUP BY i.producto_id",
        )
    }


def foto_stock(db):
    """Foto de la cantidad conservada por producto: {id: stock + unidades no canceladas}."""
    vivas = _unidades_vivas(db)
    return {fila["id"]: fila["stock"] + vivas.get(fila["id"], 0) for fila in _filas(db, "SELECT id, stock FROM productos")}


# --- Oráculos -----------------------------------------------------------------

def oraculo_totales(db):
    """(a) subtotal = suma de items; descuento = subtotal * % // 100; total = subtotal - descuento."""
    violaciones = []
    sumas = {
        fila["pedido_id"]: (fila["suma"], fila["n"])
        for fila in _filas(
            db,
            "SELECT pedido_id, SUM(precio_unitario * cantidad) AS suma, COUNT(*) AS n FROM pedido_items GROUP BY pedido_id",
        )
    }
    porcentajes = {fila["id"]: fila["porcentaje"] for fila in _filas(db, "SELECT id, porcentaje FROM cupones")}
    for p in _filas(db, "SELECT id, subtotal, descuento, total, cupon_id FROM pedidos"):
        suma, cantidad_items = sumas.get(p["id"], (0, 0))
        if cantidad_items == 0:
            violaciones.append(Violacion("a", f"pedido {p['id']}: no tiene items"))
            continue
        if p["subtotal"] != suma:
            violaciones.append(Violacion("a", f"pedido {p['id']}: subtotal {p['subtotal']} != suma de items {suma}"))
        if p["cupon_id"] is None:
            esperado_descuento = 0
        elif p["cupon_id"] in porcentajes:
            # Igual que carrito.calcular_totales: división entera (redondea para abajo).
            esperado_descuento = suma * porcentajes[p["cupon_id"]] // 100
        else:
            violaciones.append(Violacion("a", f"pedido {p['id']}: usa el cupón {p['cupon_id']}, que no existe"))
            continue
        if p["descuento"] != esperado_descuento:
            violaciones.append(
                Violacion("a", f"pedido {p['id']}: descuento {p['descuento']} != esperado {esperado_descuento}")
            )
        esperado_total = max(suma - esperado_descuento, 0)
        if p["total"] != esperado_total:
            violaciones.append(Violacion("a", f"pedido {p['id']}: total {p['total']} != esperado {esperado_total}"))
    return violaciones


def oraculo_stock_no_negativo(db):
    """(b) Ningún producto con stock negativo (ni cantidades <= 0 en carritos)."""
    violaciones = [
        Violacion("b", f"producto {f['id']}: stock negativo ({f['stock']})")
        for f in _filas(db, "SELECT id, stock FROM productos WHERE stock < 0")
    ]
    violaciones += [
        Violacion("b", f"carrito del usuario {f['usuario_id']}: cantidad {f['cantidad']} del producto {f['producto_id']}")
        for f in _filas(db, "SELECT usuario_id, producto_id, cantidad FROM carrito_items WHERE cantidad <= 0")
    ]
    return violaciones


def _a_utc(texto):
    """'2026-12-12 15:31:13' (UTC de SQLite) o ISO con zona -> datetime UTC."""
    hora = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if hora.tzinfo is None:
        hora = hora.replace(tzinfo=timezone.utc)
    return hora.astimezone(timezone.utc)


def referencias_desde_registro(entradas):
    """Del registro de peticiones: última alta/edición exitosa de cada producto.

    Devuelve ({producto_id: (stock, hora_utc)}, {nombre: (stock, hora_utc)}). Las altas
    se guardan por nombre porque el id nuevo no queda en el registro.
    """
    por_id, por_nombre = {}, {}
    for e in entradas:
        if e.get("metodo") != "POST" or e.get("status") != 302 or not e.get("cuerpo"):
            continue
        # El registro agrega " [archivo imagen: x.jpg]" al final del cuerpo: se saca.
        cuerpo = e["cuerpo"].split(" [archivo ", 1)[0]
        campos = dict(par.split("=", 1) for par in cuerpo.split("&") if "=" in par)
        stock = campos.get("stock", "")
        if not stock.strip().isdigit():
            continue
        hora = _a_utc(e["hora"])
        editado = EDITAR.match(e.get("ruta", ""))
        if editado:
            por_id[int(editado.group(1))] = (int(stock), hora)
        elif e.get("ruta") == "/admin/productos/nuevo" and campos.get("nombre"):
            por_nombre[campos["nombre"].strip()] = (int(stock), hora)
    return por_id, por_nombre


def _referencias_stock(db, foto, entradas):
    """producto_id -> (stock de referencia, hora UTC o None, origen)."""
    productos = _filas(db, "SELECT id, nombre FROM productos")
    if foto is not None:
        return {int(k): (v, None, "foto") for k, v in foto.items()}
    por_id, por_nombre = referencias_desde_registro(entradas or [])
    iniciales = {i + 1: (nombre, stock) for i, (nombre, _d, _p, stock) in enumerate(PRODUCTOS_INICIALES)}
    referencias = {}
    for p in productos:
        if p["id"] in por_id:
            stock, hora = por_id[p["id"]]
            referencias[p["id"]] = (stock, hora, "última edición del admin")
        elif p["id"] in iniciales and iniciales[p["id"]][0] == p["nombre"]:
            referencias[p["id"]] = (iniciales[p["id"]][1], None, "stock inicial de ejemplo")
        elif p["nombre"] in por_nombre:
            stock, hora = por_nombre[p["nombre"]]
            referencias[p["id"]] = (stock, hora, "alta del admin")
    return referencias


def oraculos_stock(db, foto=None, entradas=None, notas=None):
    """(c) conservación del stock y (f) los cancelados devolvieron su stock y su cupón."""
    violaciones = []
    notas = notas if notas is not None else []
    referencias = _referencias_stock(db, foto, entradas)
    items = _filas(
        db,
        "SELECT i.producto_id, i.cantidad, p.estado, p.creado FROM pedido_items i JOIN pedidos p ON p.id = i.pedido_id",
    )
    for producto in _filas(db, "SELECT id, nombre, stock FROM productos ORDER BY id"):
        pid = producto["id"]
        if pid not in referencias:
            notas.append(f"producto {pid} ({producto['nombre']}): sin stock de referencia, no verificable")
            continue
        referencia, hora, origen = referencias[pid]
        propios = [i for i in items if i["producto_id"] == pid]
        if hora is not None:
            # Solo cuentan los pedidos posteriores a la referencia. Un pedido anterior
            # cancelado puede haber devuelto su stock antes o después: no se sabe.
            if any(i["estado"] == "cancelada" and _a_utc(i["creado"]) <= hora for i in propios):
                notas.append(f"producto {pid}: hay pedidos cancelados de antes de la referencia, no verificable")
                continue
            propios = [i for i in propios if _a_utc(i["creado"]) > hora]
        vivas = sum(i["cantidad"] for i in propios if i["estado"] != "cancelada")
        canceladas = sum(i["cantidad"] for i in propios if i["estado"] == "cancelada")
        esperado = referencia - vivas
        if producto["stock"] == esperado:
            continue
        if canceladas and producto["stock"] == esperado - canceladas:
            violaciones.append(
                Violacion("f", f"producto {pid}: los pedidos cancelados no devolvieron {canceladas} unidades")
            )
        else:
            violaciones.append(
                Violacion(
                    "c",
                    f"producto {pid} ({producto['nombre']}): stock {producto['stock']} != esperado {esperado} "
                    f"({origen} {referencia} - {vivas} en pedidos no cancelados)",
                )
            )
    for f in _filas(
        db,
        "SELECT u.pedido_id FROM cupon_usos u JOIN pedidos p ON p.id = u.pedido_id WHERE p.estado = 'cancelada'",
    ):
        violaciones.append(Violacion("f", f"pedido {f['pedido_id']}: cancelado pero su cupón sigue marcado como usado"))
    return violaciones


def oraculo_cupones(db):
    """(d) Cada cupón, como mucho 1 pedido no cancelado por usuario, y el uso bien anotado."""
    violaciones = []
    for f in _filas(
        db,
        "SELECT usuario_id, cupon_id, COUNT(*) AS n FROM pedidos WHERE cupon_id IS NOT NULL "
        "AND estado != 'cancelada' GROUP BY usuario_id, cupon_id HAVING n > 1",
    ):
        violaciones.append(
            Violacion("d", f"usuario {f['usuario_id']}: usó el cupón {f['cupon_id']} en {f['n']} pedidos")
        )
    for f in _filas(
        db,
        "SELECT p.id FROM pedidos p WHERE p.cupon_id IS NOT NULL AND p.estado != 'cancelada' AND NOT EXISTS "
        "(SELECT 1 FROM cupon_usos u WHERE u.pedido_id = p.id AND u.usuario_id = p.usuario_id AND u.cupon_id = p.cupon_id)",
    ):
        violaciones.append(Violacion("d", f"pedido {f['id']}: usa cupón pero el uso no quedó anotado"))
    for f in _filas(
        db,
        "SELECT u.pedido_id FROM cupon_usos u LEFT JOIN pedidos p ON p.id = u.pedido_id "
        "WHERE p.id IS NULL OR p.usuario_id != u.usuario_id OR p.cupon_id IS NOT u.cupon_id",
    ):
        violaciones.append(Violacion("d", f"uso de cupón del pedido {f['pedido_id']}: no coincide con el pedido"))
    return violaciones


def _pagos_en_registro(entradas):
    """Del registro: {(pedido_id, usuario_id)} pagados por el flujo simulado y cantidad de avisos aceptados."""
    simulados, avisos = set(), 0
    for e in entradas:
        if e.get("metodo") != "POST":
            continue
        ruta = e.get("ruta", "")
        simulado = PAGO_SIMULADO.match(ruta)
        if simulado and e.get("status") == 302 and e.get("usuario_id") is not None:
            simulados.add((int(simulado.group(1)), e["usuario_id"]))
        elif ruta == "/pedidos/webhook-pago" and e.get("status") == 200:
            avisos += 1
    return simulados, avisos


def oraculo_pagos(db, entradas=None):
    """(e) Un pedido "pagada" pasó por el checkout y por un pago aceptado."""
    violaciones = []
    pedidos = _filas(
        db,
        "SELECT p.id, p.usuario_id, p.estado, p.creado, p.pagado, p.direccion_envio, "
        "(SELECT COUNT(*) FROM pedido_items i WHERE i.pedido_id = p.id) AS items FROM pedidos p ORDER BY p.id",
    )
    for p in pedidos:
        if p["estado"] not in ESTADOS_VALIDOS:
            violaciones.append(Violacion("e", f"pedido {p['id']}: estado desconocido {p['estado']!r}"))
        if p["estado"] != "pagada":
            if p["pagado"] is not None:
                violaciones.append(Violacion("e", f"pedido {p['id']}: está {p['estado']} pero tiene hora de pago"))
            continue
        if p["pagado"] is None:
            violaciones.append(Violacion("e", f"pedido {p['id']}: pagada sin hora de pago"))
        elif _a_utc(p["pagado"]) < _a_utc(p["creado"]):
            violaciones.append(Violacion("e", f"pedido {p['id']}: pagado antes de crearse"))
        # El checkout exige dirección de envío y carrito con items.
        if not p["direccion_envio"]:
            violaciones.append(Violacion("e", f"pedido {p['id']}: pagada sin dirección de envío (no pasó por el checkout actual)"))
        if not p["items"]:
            violaciones.append(Violacion("e", f"pedido {p['id']}: pagada sin items"))
    if entradas is not None:
        simulados, avisos = _pagos_en_registro(entradas)
        sin_pago = [p for p in pedidos if p["estado"] == "pagada" and (p["id"], p["usuario_id"]) not in simulados]
        if len(sin_pago) > avisos:
            for p in sin_pago:
                violaciones.append(
                    Violacion(
                        "e",
                        f"pedido {p['id']}: pagada sin pago simulado del dueño en el registro "
                        f"({len(sin_pago)} así y solo {avisos} avisos firmados aceptados)",
                    )
                )
    return violaciones


def oraculo_montos(db):
    """(g) Precios y totales > 0 y enteros (centavos)."""
    violaciones = []
    for f in _filas(db, "SELECT id, precio_centavos FROM productos"):
        if not _es_entero(f["precio_centavos"]) or f["precio_centavos"] <= 0:
            violaciones.append(Violacion("g", f"producto {f['id']}: precio inválido {f['precio_centavos']!r}"))
    for f in _filas(db, "SELECT id, subtotal, descuento, total FROM pedidos"):
        for campo in ("subtotal", "total"):
            if not _es_entero(f[campo]) or f[campo] <= 0:
                violaciones.append(Violacion("g", f"pedido {f['id']}: {campo} inválido {f[campo]!r}"))
        if not _es_entero(f["descuento"]) or f["descuento"] < 0:
            violaciones.append(Violacion("g", f"pedido {f['id']}: descuento inválido {f['descuento']!r}"))
    for f in _filas(db, "SELECT pedido_id, precio_unitario, cantidad FROM pedido_items"):
        if not _es_entero(f["precio_unitario"]) or f["precio_unitario"] <= 0:
            violaciones.append(Violacion("g", f"pedido {f['pedido_id']}: precio de item inválido {f['precio_unitario']!r}"))
        if not _es_entero(f["cantidad"]) or f["cantidad"] <= 0:
            violaciones.append(Violacion("g", f"pedido {f['pedido_id']}: cantidad de item inválida {f['cantidad']!r}"))
    return violaciones


def oraculo_roles(db):
    """(h) Ningún usuario con rol distinto de cliente/admin."""
    return [
        Violacion("h", f"usuario {f['id']}: rol inválido {f['rol']!r}")
        for f in _filas(db, "SELECT id, rol FROM usuarios")
        if f["rol"] not in ROLES_VALIDOS
    ]


def oraculo_un_pendiente(db):
    """(i) Cada cliente tiene a lo sumo 1 pedido pendiente."""
    return [
        Violacion("i", f"usuario {f['usuario_id']}: {f['n']} pedidos pendientes a la vez")
        for f in _filas(
            db, "SELECT usuario_id, COUNT(*) AS n FROM pedidos WHERE estado = 'pendiente' GROUP BY usuario_id HAVING n > 1"
        )
    ]


def revisar(db, foto=None, entradas=None, notas=None):
    """Corre todos los oráculos. Devuelve la lista de violaciones (vacía = todo bien)."""
    return (
        oraculo_totales(db)
        + oraculo_stock_no_negativo(db)
        + oraculos_stock(db, foto=foto, entradas=entradas, notas=notas)
        + oraculo_cupones(db)
        + oraculo_pagos(db, entradas=entradas)
        + oraculo_montos(db)
        + oraculo_roles(db)
        + oraculo_un_pendiente(db)
    )


# --- Comando: flask --app tienda oraculos --db <archivo> ----------------------

def _leer_registro(archivo):
    entradas = []
    for ruta in (archivo + ".1", archivo):
        if not os.path.exists(ruta):
            continue
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                try:
                    entradas.append(json.loads(linea))
                except ValueError:
                    continue
    return entradas


@click.command("oraculos")
@click.option("--db", "ruta_db", required=True, type=click.Path(dir_okay=False), help="Base SQLite a revisar (se abre solo para leer).")
@click.option("--registro", default=None, type=click.Path(dir_okay=False), help="Registro de peticiones (jsonl) para revisar pagos y ediciones del admin.")
@click.option("--foto", default=None, type=click.Path(dir_okay=False), help="Foto de stock (json) sacada antes con --guardar-foto.")
@click.option("--guardar-foto", default=None, type=click.Path(dir_okay=False), help="Guarda la foto de stock actual en este archivo y termina.")
def oraculos_comando(ruta_db, registro, foto, guardar_foto):
    """Revisa que la base no tenga estados imposibles. Imprime OK o las violaciones."""
    try:
        db = abrir_solo_lectura(ruta_db)
    except FileNotFoundError:
        raise click.ClickException(f"No existe la base {ruta_db}.")
    try:
        if guardar_foto:
            with open(guardar_foto, "w", encoding="utf-8") as f:
                json.dump(foto_stock(db), f)
            click.echo(f"Foto de stock guardada en {guardar_foto}.")
            return
        datos_foto = None
        if foto:
            with open(foto, encoding="utf-8") as f:
                datos_foto = json.load(f)
        entradas = _leer_registro(registro) if registro else None
        notas = []
        violaciones = revisar(db, foto=datos_foto, entradas=entradas, notas=notas)
    finally:
        db.close()

    click.echo(f"Base: {ruta_db}")
    if registro:
        click.echo(f"Registro: {registro} ({len(entradas)} peticiones)")
    for nota in notas:
        click.echo(f"  nota: {nota}")
    if not violaciones:
        click.echo("OK: ningún estado imposible (0 violaciones).")
        return
    click.echo(f"FALLA: {len(violaciones)} violaciones encontradas:")
    for v in violaciones:
        click.echo(f"  {v}")
    raise SystemExit(1)


def init_app(app):
    app.cli.add_command(oraculos_comando)
