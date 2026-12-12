"""Siembra la base de la tienda COPIA con datos inventados, creíbles y con canarios.

La copia es la misma tienda (mismo código) pero con otra base. Acá se cargan clientes,
pedidos y reseñas inventados para que el atacante tenga "algo" que mirar sin tocar
ningún dato real. Tienen que parecer de una tienda de verdad, así no nota la trampa.

- Las personas son inventadas. Los emails están en dominios reservados que no son de
  nadie (example.com, example.net, example.org y subdominios: RFC 2606).
- Cada persona lleva un CANARIO: un código único (ej. "csvfpg") que aparece en su email
  (lucia.ferreyra+csvfpg@example.com) y, escondido en las 3 letras del código postal,
  en su dirección. Si alguno aparece afuera, se robaron datos de la trampa.
  La lista y el buscador están en portero/canarios.py.
- Las contraseñas son al azar y no se guardan en ningún lado: nadie puede entrar.
- Los productos se copian de la base real (si se pasa --real): mismos nombres, precios,
  stock e imágenes. Si no, quedan los productos de ejemplo de la tienda.
- Pedidos de hoy (pagados, cancelados y alguno pendiente de pago) y de días anteriores.
- Se puede correr varias veces: si ya hay datos, no los duplica; corre las fechas para
  que sigan siendo "de hoy" y vuelve a copiar los productos de la real.

Uso:
    python -m portero.datos_falsos portero/copia.db [--real instance/tienda.db]
"""

import os
import random
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# (canario, email sin el canario, nombre, calle y número, código postal CPA, localidad)
# El CPA argentino es letra de provincia + 4 dígitos + 3 letras de manzana: las 3 letras
# finales también son únicas por persona (segundo canario, dentro de la dirección).
PERSONAS = [
    ("csvfpg", "lucia.ferreyra@example.com", "Lucía Ferreyra", "Av. Rivadavia 5821, Piso 3 B", "C1406MTD", "CABA"),
    ("cm7gzx", "martingomez87@example.net", "Martín Gómez", "Calle 12 N.º 1547", "B1900GZB", "La Plata, Buenos Aires"),
    ("czvzve", "vale.sosa@mail.example.com", "Valentina Sosa", "Bv. San Juan 742, 5.º A", "X5000PJH", "Córdoba"),
    ("cfjfzy", "matias.herrera@example.org", "Matías Herrera", "Pellegrini 1320, Dto. 2", "S2000JSJ", "Rosario, Santa Fe"),
    ("c5887y", "camibenitez@example.com", "Camila Benítez", "Av. Colón 2290", "B7600NZT", "Mar del Plata, Buenos Aires"),
    ("c6w7pv", "facu.acosta@correo.example.com", "Facundo Acosta", "San Martín 455", "M5500PKS", "Mendoza"),
    ("cxq4sp", "flor.medina@example.net", "Florencia Medina", "Av. Mate de Luna 2870", "T4000SKD", "San Miguel de Tucumán"),
    ("cb3nxz", "nicolas.ruiz@example.com", "Nicolás Ruiz", "Av. Cabildo 2140, Piso 7 C", "C1428UXP", "CABA"),
    ("c4a63y", "agustina.romero@example.org", "Agustina Romero", "Belgrano 1136", "A4400DVR", "Salta"),
    ("ch7vjq", "jcastro@mail.example.com", "Joaquín Castro", "Av. Mitre 1830", "B1870LME", "Avellaneda, Buenos Aires"),
    ("carnuz", "sofia.gimenez@example.com", "Sofía Giménez", "Moreno 980, Piso 1 A", "Q8300XTR", "Neuquén"),
    ("cv347d", "tomas.molina@example.net", "Tomás Molina", "Av. Maipú 2455", "B1636PMW", "Olivos, Buenos Aires"),
    ("cfy7va", "julirios@correo.example.com", "Julieta Ríos", "Urquiza 615", "E3100USG", "Paraná, Entre Ríos"),
    ("c2hre2", "franco.aguirre@example.com", "Franco Aguirre", "Av. Freyre 2240", "S3000RGH", "Santa Fe"),
    ("c5m7ck", "mica.dominguez@example.org", "Micaela Domínguez", "Av. Juan B. Justo 4410, Piso 4 D", "C1416JAD", "CABA"),
    ("cqy3mk", "santipaz@example.com", "Santiago Paz", "Las Heras 1020", "B1704RUX", "Ramos Mejía, Buenos Aires"),
    ("c6zmj8", "rocio.villalba@mail.example.com", "Rocío Villalba", "Av. Vélez Sarsfield 1555", "X5016TJY", "Córdoba"),
    ("cp6fsq", "fede.luna@example.net", "Federico Luna", "25 de Mayo 1340", "R8400UQW", "Bariloche, Río Negro"),
    ("c5ahvg", "carolina.ojeda@example.com", "Carolina Ojeda", "Av. Libertador 1890 (O)", "J5400UJY", "San Juan"),
    ("cunfbb", "gperalta@example.org", "Gonzalo Peralta", "Alem 760, Piso 2 B", "B8000ULM", "Bahía Blanca, Buenos Aires"),
]

# El admin de la copia: contraseña al azar, nadie puede entrar. También lleva canario.
ADMIN = ("c9dkqg", "administracion@example.com", "Administración")

# CEBOS: secretos inventados que la copia sirve en su /.env falso (ver canarios.py).
# No sirven en ningún lado; cada valor es único y es un canario: si alguno llega a la
# tienda REAL (un login con la clave, el cupón en el carrito), es alguien que robó la trampa.
CEBOS = {
    "SECRET_KEY": "93a8129ac219bf2187b145ef0073c81b21124f7861d825c510053dd6dfee648f",
    "PAGO_SECRETO": "abc8d7313b4a46aaba06e1d5a3aa29a62bb1f598ffba62e4",
    "DB_CLAVE": "JT8kwAnEIWj3kTk76X",
    "ADMIN_CLAVE": "Mostrador.9TXK-2026",
    "CUPON_EMPLEADOS": "EQUIPO40TXK",
    "ENVIOS_TOKEN": "65ys56wiZC64Lwmc0st5n0CxjCRUr91y0U6blwxw",
    "SMTP_CLAVE": "j8o1sbDqH3MzqjcZQy1Q",
}
CUPON_EMPLEADOS_PORCENTAJE = 40  # en la copia el cupón del .env falso "anda", para que sea creíble

# Reseñas por producto (nombre del producto). Cada texto es único: también sirve de canario
# (si aparece copiado en otro lado, salió de la copia).
RESENAS_POR_PRODUCTO = {
    "Yerba Mate 1 kg": [
        "Rinde un montón y no se lava enseguida. Para mi gusto tiene un poquito de palo de más.",
        "La compro siempre, llegó bien cerrada y con fecha larga.",
    ],
    "Mate de calabaza": [
        "Vino curado como dice. Lindo tamaño para la mano, ni muy grande ni muy chico.",
        "Es más oscuro que en la foto pero me gustó igual.",
    ],
    "Bombilla de alpaca": [
        "El filtro se desarma fácil para lavarlo, eso suma mucho.",
        "Buena terminación, no se tapa con yerba fina.",
    ],
    "Termo 1 L": [
        "Le puse agua a la mañana y a la noche todavía estaba para el mate. Recomendado.",
        "Caro pero lo vale. El pico cebador anda bárbaro.",
    ],
    "Dulce de leche 400 g": [
        "Bien espeso, como el de antes. En casa no duró ni dos días.",
        "Rico, aunque lo prefiero un poco menos dulce.",
    ],
    "Alfajores x6": [
        "El chocolate es bueno de verdad, no es baño de repostería.",
        "Llegaron enteros, bien embalados. Los voy a volver a pedir.",
    ],
    "Café molido 500 g": [
        "Molienda justa para mi cafetera de filtro. Sabor suave, nada amargo.",
        "Aroma muy bueno al abrir el paquete.",
    ],
    "Taza de cerámica": [
        "Simple y linda, va al lavavajillas sin problema.",
    ],
    "Galletitas de avena": [
        "Ideales para la merienda con mate, no son tan secas.",
    ],
    "Miel pura 500 g": [
        "Se nota que es pura, a la semana ya estaba cristalizando como corresponde.",
        "Muy rica, el frasco cierra bien y no chorrea.",
    ],
}
# Para productos que solo existen en la real (los cargó el admin) y no están arriba.
RESENAS_GENERICAS = [
    "Llegó antes de lo que decía el seguimiento. Todo bien.",
    "Buena calidad para el precio, lo volvería a comprar.",
    "Cumple con lo que promete. Atención rápida por mail.",
    "Lo compré para regalar y gustó mucho.",
]

VENCE_PENDIENTE = timedelta(minutes=15)  # igual que la tienda (PEDIDO_VENCE_MINUTOS)


# --- Datos derivados (los usa también canarios.py) -----------------------------

def email_de(canario, email):
    """'lucia.ferreyra@example.com' + 'csvfpg' -> 'lucia.ferreyra+csvfpg@example.com'."""
    usuario, dominio = email.split("@", 1)
    return f"{usuario}+{canario}@{dominio}"


def direccion_de(calle, cpa, localidad):
    return f"{calle}, {cpa} {localidad}"


def usuarios_falsos():
    """Lista de dicts con los datos tal como quedan en la base de la copia."""
    lista = [
        {"canario": c, "email": email_de(c, e), "nombre": n, "direccion": direccion_de(calle, cpa, loc), "cpa": cpa}
        for c, e, n, calle, cpa, loc in PERSONAS
    ]
    canario, email, nombre = ADMIN
    lista.append({"canario": canario, "email": email_de(canario, email), "nombre": nombre, "direccion": "", "cpa": ""})
    return lista


def todas_las_resenas():
    return [texto for textos in RESENAS_POR_PRODUCTO.values() for texto in textos] + RESENAS_GENERICAS


# --- Fechas -------------------------------------------------------------------------

def _texto(fecha):
    """Formato de CURRENT_TIMESTAMP de SQLite (UTC), igual que lo que guarda la tienda."""
    return fecha.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _correr_fechas(db, emails):
    """Si la copia ya estaba sembrada de otro día, corre todas sus fechas los días que
    pasaron: los pedidos siguen siendo "de hoy". Devuelve cuántos días corrió."""
    marcas = ",".join("?" * len(emails))
    ultimo = db.execute(
        f"SELECT MAX(p.creado) FROM pedidos p JOIN usuarios u ON u.id = p.usuario_id WHERE u.email IN ({marcas})",
        emails,
    ).fetchone()[0]
    if not ultimo:
        return 0
    ahora = datetime.now(timezone.utc)
    ultimo = datetime.strptime(ultimo, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    dias = (ahora.date() - ultimo.date()).days
    if ultimo + timedelta(days=dias) > ahora - timedelta(minutes=5):
        dias -= 1  # nunca fechas en el futuro
    if dias <= 0:
        return 0
    corrimiento = f"+{dias} days"
    ids = f"SELECT id FROM usuarios WHERE email IN ({marcas})"
    db.execute(f"UPDATE usuarios SET creado = datetime(creado, ?) WHERE email IN ({marcas})", (corrimiento, *emails))
    db.execute(
        f"UPDATE pedidos SET creado = datetime(creado, ?), pagado = datetime(pagado, ?) WHERE usuario_id IN ({ids})",
        (corrimiento, corrimiento, *emails),
    )
    db.execute(f"UPDATE resenas SET creado = datetime(creado, ?) WHERE usuario_id IN ({ids})", (corrimiento, *emails))
    return dias


def _cerrar_pendientes_viejos(db, emails):
    """Los pendientes inventados que ya vencieron pasan a cancelados SIN devolver stock
    (su stock se vuelve a copiar de la real). Así la copia no termina con más stock."""
    marcas = ",".join("?" * len(emails))
    db.execute(
        f"UPDATE pedidos SET estado = 'cancelada' WHERE estado = 'pendiente' AND creado <= datetime('now', ?) "
        f"AND usuario_id IN (SELECT id FROM usuarios WHERE email IN ({marcas}))",
        (f"-{int(VENCE_PENDIENTE.total_seconds() // 60)} minutes", *emails),
    )


# --- Productos: los mismos que la real -------------------------------------------

COLUMNAS_PRODUCTO = ("id", "nombre", "descripcion", "precio_centavos", "stock", "imagen", "activo")


def copiar_productos(db, ruta_real):
    """Copia los productos de la base real (solo lectura). Devuelve cuántos copió.
    Los cupones NO se copian: serían un secreto de la real servido al atacante."""
    if not ruta_real or not os.path.exists(ruta_real):
        return 0
    uri = Path(ruta_real).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as real:
        try:
            filas = real.execute(f"SELECT {', '.join(COLUMNAS_PRODUCTO)} FROM productos ORDER BY id").fetchall()
        except sqlite3.Error:
            return 0
    if not filas:
        return 0
    ids = [fila[0] for fila in filas]
    for fila in filas:
        db.execute(
            "INSERT INTO productos (id, nombre, descripcion, precio_centavos, stock, imagen, activo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET nombre = excluded.nombre, "
            "descripcion = excluded.descripcion, precio_centavos = excluded.precio_centavos, "
            "stock = excluded.stock, imagen = excluded.imagen, activo = excluded.activo",
            fila,
        )
    # Los que no están en la real se ocultan (no se borran: los pedidos los nombran).
    db.execute(f"UPDATE productos SET activo = 0 WHERE id NOT IN ({','.join('?' * len(ids))})", ids)
    return len(filas)


# --- Sembrar -----------------------------------------------------------------------

def _app_de_la_copia(ruta_db):
    """Arma la app con la base de la copia (crea tablas y productos de ejemplo si faltan).
    Usa una clave al azar y después deja las variables de entorno como estaban."""
    from tienda import create_app

    antes = {k: os.environ.get(k) for k in ("DATABASE", "SECRET_KEY")}
    os.environ["DATABASE"] = os.path.abspath(ruta_db)
    os.environ["SECRET_KEY"] = secrets.token_hex(32)
    try:
        return create_app()
    finally:
        for clave, valor in antes.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor


def _cargar(db, azar, ahora):
    """Inserta clientes, pedidos y reseñas inventados. Devuelve cuántos clientes agregó."""
    from werkzeug.security import generate_password_hash

    productos = db.execute(
        "SELECT id, nombre, precio_centavos, stock FROM productos WHERE activo = 1 ORDER BY id"
    ).fetchall()
    if not productos:
        raise RuntimeError("la copia no tiene productos activos")
    cupon = db.execute("SELECT id, porcentaje FROM cupones WHERE codigo = 'BIENVENIDA10' AND activo = 1").fetchone()
    textos_libres = {nombre: list(textos) for nombre, textos in RESENAS_POR_PRODUCTO.items()}
    genericas = list(RESENAS_GENERICAS)
    # Dos clientes quedan con un pedido recién hecho, todavía sin pagar.
    con_pendiente = set(azar.sample(range(len(PERSONAS)), 2))

    def pedido(usuario_id, direccion, creado, estado, con_cupon=False):
        elegidos = azar.sample(list(productos), azar.choice([1, 1, 1, 2, 2, 3]))
        items = [(p, azar.choice([1, 1, 1, 2, 2, 3])) for p in elegidos]
        if estado == "pendiente":
            # Un pendiente retiene stock (como en la tienda). Solo si alcanza.
            items = [(p, c) for p, c in items if p["stock"] - c >= 1] or [(max(productos, key=lambda p: p["stock"]), 1)]
        subtotal = sum(p["precio_centavos"] * c for p, c in items)
        descuento = subtotal * cupon["porcentaje"] // 100 if (con_cupon and cupon) else 0
        pagado = _texto(creado + timedelta(minutes=azar.randint(1, 4), seconds=azar.randint(0, 59))) \
            if estado == "pagada" else None
        pedido_id = db.execute(
            "INSERT INTO pedidos (usuario_id, estado, subtotal, descuento, total, cupon_id, direccion_envio, creado, pagado) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (usuario_id, estado, subtotal, descuento, subtotal - descuento,
             cupon["id"] if descuento else None, direccion, _texto(creado), pagado),
        ).lastrowid
        db.executemany(
            "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad) VALUES (?, ?, ?, ?, ?)",
            [(pedido_id, p["id"], p["nombre"], p["precio_centavos"], c) for p, c in items],
        )
        if descuento:
            db.execute("INSERT INTO cupon_usos (usuario_id, cupon_id, pedido_id) VALUES (?, ?, ?)",
                       (usuario_id, cupon["id"], pedido_id))
        if estado == "pendiente":
            for p, c in items:
                db.execute("UPDATE productos SET stock = stock - ? WHERE id = ? AND stock >= ?", (c, p["id"], c))
        return items

    def hace(**cuanto):
        """Una fecha en el pasado, con segundos al azar (nada de horas "redondas")."""
        return ahora - timedelta(**cuanto, seconds=azar.randint(0, 59))

    # Altas en orden de fecha (los ids suben con la fecha, como en una tienda de verdad).
    # Primero el admin, que abrió la tienda.
    admin = usuarios_falsos()[-1]
    db.execute(
        "INSERT INTO usuarios (email, password_hash, rol, nombre, creado) VALUES (?, ?, 'admin', ?, ?)",
        (admin["email"], generate_password_hash(secrets.token_urlsafe(32)), admin["nombre"],
         _texto(hace(days=300, hours=azar.randint(0, 23), minutes=azar.randint(0, 59)))),
    )
    clientes = usuarios_falsos()[:-1]
    altas = sorted((hace(days=azar.randint(25, 240), hours=azar.randint(0, 23), minutes=azar.randint(0, 59)), i)
                   for i in range(len(clientes)))
    ids = {}
    for alta, i in altas:
        dato = clientes[i]
        ids[i] = db.execute(
            "INSERT INTO usuarios (email, password_hash, nombre, direccion, creado) VALUES (?, ?, ?, ?, ?)",
            (dato["email"], generate_password_hash(secrets.token_urlsafe(24)), dato["nombre"], dato["direccion"],
             _texto(alta)),
        ).lastrowid

    # Pedidos planeados: (fecha, cliente, estado, con cupón, es de días anteriores).
    planeados = []
    for i in range(len(clientes)):
        # Uno de días anteriores (ya entregado): de esos salen las reseñas.
        estado = "cancelada" if azar.random() < 0.15 else "pagada"
        planeados.append((hace(days=azar.randint(2, 20), hours=azar.randint(0, 10), minutes=azar.randint(0, 59)),
                          i, estado, estado == "pagada" and azar.random() < 0.35, True))
        # Hoy (últimas 10 horas): la mayoría pagados, algunos cancelados.
        for _ in range(azar.choice([0, 1, 1, 1, 2])):
            planeados.append((hace(minutes=azar.randint(25, 600)), i,
                              "cancelada" if azar.random() < 0.2 else "pagada", False, False))
        if i in con_pendiente:
            planeados.append((hace(minutes=azar.randint(2, 9)), i, "pendiente", False, False))

    # Se insertan en orden de fecha: los números de pedido suben con la hora.
    resenables = []
    for creado, i, estado, con_cupon, anterior in sorted(planeados):
        items = pedido(ids[i], clientes[i]["direccion"], creado, estado, con_cupon)
        if anterior and estado == "pagada":
            resenables.append((creado, i, items))

    # La mayoría de los que ya recibieron su pedido deja una reseña de algo que compró.
    for creado, i, items in resenables:
        if azar.random() >= 0.85:
            continue
        for producto, _cantidad in items:
            libres = textos_libres.get(producto["nombre"]) or genericas
            if libres:
                texto = libres.pop(azar.randrange(len(libres)))
                fecha = creado + timedelta(days=azar.randint(1, 3), hours=azar.randint(1, 9),
                                           minutes=azar.randint(0, 59), seconds=azar.randint(0, 59))
                fecha = min(fecha, hace(minutes=azar.randint(30, 300)))
                db.execute("INSERT INTO resenas (producto_id, usuario_id, texto, creado) VALUES (?, ?, ?, ?)",
                           (producto["id"], ids[i], texto, _texto(fecha)))
                break
    return len(clientes)


def sembrar(ruta_db, ruta_real=None):
    """Crea la base (si no existe), copia los productos de la real y carga los datos
    inventados. Devuelve cuántos clientes agregó (0 si ya estaban: solo refresca)."""
    from tienda.db import get_db

    app = _app_de_la_copia(ruta_db)
    emails = [u["email"] for u in usuarios_falsos()]
    with app.app_context():
        db = get_db()
        ya_hay = db.execute(
            f"SELECT COUNT(*) FROM usuarios WHERE email IN ({','.join('?' * len(emails))})", emails
        ).fetchone()[0]
        if ya_hay:
            # Primero se cierran los pendientes que ya vencieron (con su fecha de verdad).
            _cerrar_pendientes_viejos(db, emails)
            _correr_fechas(db, emails)
            copiar_productos(db, ruta_real)
            db.commit()
            return 0

        copiar_productos(db, ruta_real)
        # El cupón del .env falso existe en la copia (en la real no).
        db.execute("INSERT OR IGNORE INTO cupones (codigo, porcentaje) VALUES (?, ?)",
                   (CEBOS["CUPON_EMPLEADOS"], CUPON_EMPLEADOS_PORCENTAJE))
        # Siempre la misma "historia" (para que la demo se repita igual); las fechas son de hoy.
        agregados = _cargar(db, random.Random(2026), datetime.now(timezone.utc))
        db.commit()
    return agregados


def main(argumentos):
    if len(argumentos) == 1:
        ruta, real = argumentos[0], None
    elif len(argumentos) == 3 and argumentos[1] == "--real":
        ruta, real = argumentos[0], argumentos[2]
    else:
        print("Uso: python -m portero.datos_falsos <base de la copia> [--real <base de la real>]", file=sys.stderr)
        return 2
    cantidad = sembrar(ruta, real)
    origen = f"productos copiados de {real}" if real and os.path.exists(real) else "productos de ejemplo"
    print(f"Copia lista: {cantidad} clientes inventados en {ruta} ({origen})." if cantidad
          else f"La copia ya tenía datos inventados ({ruta}): fechas y productos al día ({origen}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
