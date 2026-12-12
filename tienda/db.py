"""Base de datos SQLite. Todas las consultas usan parámetros (?), nunca texto pegado."""

import sqlite3

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    rol TEXT NOT NULL DEFAULT 'cliente' CHECK (rol IN ('cliente', 'admin')),
    nombre TEXT NOT NULL DEFAULT '',
    direccion TEXT NOT NULL DEFAULT '',
    -- Sube en cada logout: invalida las cookies de sesión viejas.
    ver_sesion INTEGER NOT NULL DEFAULT 0,
    creado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS productos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    descripcion TEXT NOT NULL DEFAULT '',
    precio_centavos INTEGER NOT NULL CHECK (precio_centavos > 0),
    stock INTEGER NOT NULL CHECK (stock >= 0),
    imagen TEXT NOT NULL DEFAULT 'img/producto.svg',
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS carrito_items (
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    cantidad INTEGER NOT NULL CHECK (cantidad > 0),
    PRIMARY KEY (usuario_id, producto_id)
);

CREATE TABLE IF NOT EXISTS cupones (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    porcentaje INTEGER NOT NULL CHECK (porcentaje BETWEEN 1 AND 90),
    activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS pedidos (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'pagada', 'cancelada')),
    subtotal INTEGER NOT NULL,
    descuento INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL CHECK (total > 0),
    cupon_id INTEGER REFERENCES cupones(id),
    direccion_envio TEXT NOT NULL DEFAULT '',
    creado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    pagado TEXT
);

CREATE TABLE IF NOT EXISTS pedido_items (
    pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    nombre TEXT NOT NULL,
    precio_unitario INTEGER NOT NULL,
    cantidad INTEGER NOT NULL CHECK (cantidad > 0)
);

-- Un cupón se usa una sola vez por cuenta.
CREATE TABLE IF NOT EXISTS cupon_usos (
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    cupon_id INTEGER NOT NULL REFERENCES cupones(id),
    pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
    UNIQUE (usuario_id, cupon_id)
);

CREATE TABLE IF NOT EXISTS resenas (
    id INTEGER PRIMARY KEY,
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    texto TEXT NOT NULL CHECK (length(texto) BETWEEN 1 AND 1000),
    creado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

PRODUCTOS_INICIALES = [
    ("Yerba Mate 1 kg", "Yerba con palo, sabor intenso.", 450000, 40),
    ("Mate de calabaza", "Mate curado, tamaño mediano.", 890000, 15),
    ("Bombilla de alpaca", "Bombilla con filtro desmontable.", 650000, 25),
    ("Termo 1 L", "Mantiene el agua caliente 24 horas.", 2450000, 10),
    ("Dulce de leche 400 g", "Clásico, para untar.", 320000, 50),
    ("Alfajores x6", "Rellenos de dulce de leche, bañados en chocolate.", 540000, 30),
    ("Café molido 500 g", "Tostado medio, molienda para filtro.", 780000, 20),
    ("Taza de cerámica", "Taza blanca de 350 ml.", 410000, 35),
    ("Galletitas de avena", "Paquete de 300 g.", 210000, 60),
    ("Miel pura 500 g", "Miel de flores, sin aditivos.", 560000, 18),
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_e=None):
    conexion = g.pop("db", None)
    if conexion is not None:
        conexion.close()


def init_db():
    conexion = get_db()
    conexion.executescript(ESQUEMA)
    _indice_resena_unica(conexion)
    # Bases creadas antes de agregar ver_sesion: se agrega la columna.
    columnas = {fila["name"] for fila in conexion.execute("PRAGMA table_info(usuarios)")}
    if "ver_sesion" not in columnas:
        conexion.execute("ALTER TABLE usuarios ADD COLUMN ver_sesion INTEGER NOT NULL DEFAULT 0")
    if conexion.execute("SELECT COUNT(*) FROM productos").fetchone()[0] == 0:
        conexion.executemany(
            "INSERT INTO productos (nombre, descripcion, precio_centavos, stock) VALUES (?, ?, ?, ?)",
            PRODUCTOS_INICIALES,
        )
        conexion.execute("INSERT INTO cupones (codigo, porcentaje) VALUES (?, ?)", ("BIENVENIDA10", 10))
    conexion.commit()


def _indice_resena_unica(conexion):
    """Una reseña por usuario y producto, garantizada por la base (no solo por Python).

    Si una base vieja ya tiene reseñas repetidas (por la carrera de dos POST a la vez),
    se deja la más antigua de cada par y se borran las otras antes de crear el índice.
    """
    conexion.execute(
        "DELETE FROM resenas WHERE id NOT IN "
        "(SELECT MIN(id) FROM resenas GROUP BY usuario_id, producto_id)"
    )
    conexion.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS resenas_usuario_producto ON resenas (usuario_id, producto_id)"
    )


@click.command("init-db")
def init_db_comando():
    """Crea las tablas y carga los productos de ejemplo."""
    init_db()
    click.echo("Base de datos lista.")


@click.command("crear-admin")
@click.argument("email")
@click.password_option("--clave", prompt="Contraseña del admin")
def crear_admin_comando(email, clave):
    """Crea un admin. La contraseña se pide por teclado, nunca queda en el código."""
    if len(clave) < 10:
        raise click.ClickException("La contraseña del admin debe tener al menos 10 caracteres.")
    conexion = get_db()
    conexion.execute(
        "INSERT INTO usuarios (email, password_hash, rol) VALUES (?, ?, 'admin') "
        "ON CONFLICT(email) DO UPDATE SET password_hash = excluded.password_hash, rol = 'admin', ver_sesion = ver_sesion + 1",
        (email.strip().lower(), generate_password_hash(clave)),
    )
    conexion.commit()
    click.echo(f"Admin {email} listo.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_comando)
    app.cli.add_command(crear_admin_comando)
    with app.app_context():
        init_db()
