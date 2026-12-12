"""Siembra la base de la tienda COPIA con datos inventados.

La copia es la misma tienda (mismo código, mismos productos) pero con otra base.
Acá se cargan usuarios, direcciones, pedidos y reseñas claramente ficticios, para
que el atacante tenga "algo" que mirar sin tocar ningún dato real.

- Todos los emails son @ejemplo.invalid (dominio reservado que no existe).
- Las contraseñas son al azar y no se guardan en ningún lado: nadie puede entrar.
- Se puede correr varias veces: si ya hay datos ficticios, no hace nada.

Uso:
    python -m portero.datos_falsos portero/copia.db
"""

import os
import random
import secrets
import sys

DOMINIO = "ejemplo.invalid"

USUARIOS = [
    ("lucia.inventada", "Lucía Inventada", "Calle Ficticia 123, Ciudad Imaginaria"),
    ("marcos.prueba", "Marcos Prueba", "Av. de Mentira 456, Pueblo Falso"),
    ("sofia.ejemplo", "Sofía Ejemplo", "Pasaje Inexistente 789, Villa Ficción"),
    ("juan.ficticio", "Juan Ficticio", "Bulevar Simulado 1010, Barrio Inventado"),
    ("ana.demo", "Ana Demo", "Calle Ilusión 55, Localidad de Prueba"),
    ("pedro.falso", "Pedro Falso", "Ruta Imaginaria km 12, Paraje Ejemplo"),
    ("carla.simulada", "Carla Simulada", "Diagonal Ficticia 321, Ciudad Demo"),
    ("diego.inventado", "Diego Inventado", "Camino de Prueba 900, Pueblo Inventado"),
    ("valeria.ejemplo", "Valeria Ejemplo", "Calle Falsa 742, Springfield Imaginario"),
    ("tomas.prueba", "Tomás Prueba", "Av. Siempre Falsa 1234, Villa Demo"),
]

RESENAS = [
    "Muy bueno, llegó rápido.",
    "Rico, lo volvería a comprar.",
    "Buena calidad para el precio.",
    "Cumple, nada del otro mundo.",
    "Excelente, lo recomiendo.",
]


def sembrar(ruta_db):
    """Crea la base (si no existe) y carga los datos ficticios. Devuelve cuántos usuarios agregó."""
    from werkzeug.security import generate_password_hash

    from tienda import create_app
    from tienda.db import get_db

    # La app se arma con la base de la copia y una clave al azar (la copia usa la suya
    # al correr). Después se dejan las variables de entorno como estaban.
    antes = {k: os.environ.get(k) for k in ("DATABASE", "SECRET_KEY")}
    os.environ["DATABASE"] = os.path.abspath(ruta_db)
    os.environ["SECRET_KEY"] = secrets.token_hex(32)
    try:
        app = create_app()
    finally:
        for clave, valor in antes.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
    azar = random.Random(2026)  # siempre los mismos datos, para que la demo se repita igual
    with app.app_context():
        db = get_db()
        ya_hay = db.execute("SELECT COUNT(*) FROM usuarios WHERE email LIKE ?", (f"%@{DOMINIO}",)).fetchone()[0]
        if ya_hay:
            return 0

        productos = db.execute("SELECT id, nombre, precio_centavos FROM productos ORDER BY id").fetchall()
        agregados = 0
        for usuario, nombre, direccion in USUARIOS:
            cursor = db.execute(
                "INSERT INTO usuarios (email, password_hash, nombre, direccion) VALUES (?, ?, ?, ?)",
                (f"{usuario}@{DOMINIO}", generate_password_hash(secrets.token_urlsafe(24)), nombre, direccion),
            )
            usuario_id = cursor.lastrowid
            agregados += 1

            # Entre 1 y 3 pedidos por usuario.
            for _ in range(azar.randint(1, 3)):
                elegidos = azar.sample(list(productos), azar.randint(1, 3))
                items = [(p, azar.randint(1, 3)) for p in elegidos]
                subtotal = sum(p["precio_centavos"] * cantidad for p, cantidad in items)
                estado = azar.choice(["pagada", "pagada", "pendiente", "cancelada"])
                pedido = db.execute(
                    "INSERT INTO pedidos (usuario_id, estado, subtotal, total, direccion_envio, pagado) "
                    "VALUES (?, ?, ?, ?, ?, CASE WHEN ? = 'pagada' THEN CURRENT_TIMESTAMP END)",
                    (usuario_id, estado, subtotal, subtotal, direccion, estado),
                ).lastrowid
                db.executemany(
                    "INSERT INTO pedido_items (pedido_id, producto_id, nombre, precio_unitario, cantidad) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [(pedido, p["id"], p["nombre"], p["precio_centavos"], cantidad) for p, cantidad in items],
                )

            # Algunos dejan una reseña.
            if azar.random() < 0.6:
                producto = azar.choice(productos)
                db.execute(
                    "INSERT INTO resenas (producto_id, usuario_id, texto) VALUES (?, ?, ?)",
                    (producto["id"], usuario_id, azar.choice(RESENAS)),
                )

        # Un "admin" ficticio con contraseña al azar: nadie puede entrar con él.
        db.execute(
            "INSERT INTO usuarios (email, password_hash, rol, nombre) VALUES (?, ?, 'admin', ?)",
            (f"admin@{DOMINIO}", generate_password_hash(secrets.token_urlsafe(32)), "Admin Ficticio"),
        )
        db.commit()
    return agregados


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Uso: python -m portero.datos_falsos <ruta de la base de la copia>", file=sys.stderr)
        sys.exit(2)
    cantidad = sembrar(sys.argv[1])
    print(f"Copia lista: {cantidad} usuarios ficticios agregados en {sys.argv[1]}." if cantidad
          else f"La copia ya tenía datos ficticios ({sys.argv[1]}).")
