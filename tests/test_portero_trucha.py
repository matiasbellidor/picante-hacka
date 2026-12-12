"""Pruebas de la tienda copia: que sea creíble y que sus canarios funcionen.

- Datos inventados con pinta real: clientes argentinos, pedidos de hoy en varios estados,
  reseñas de gente que compró, ids que suben con la fecha, mismos productos que la real.
- Nada "delator" (ficticio, falso, prueba...) y emails solo en dominios reservados.
- Cada dato inventado lleva un canario único; el buscador lo encuentra en un log aunque
  venga codificado (%40, &#43;...), y la copia anota cuando muestra uno.
- Real y copia responden igual (status, headers, catálogo) para lo que no es dato inventado.
"""

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from portero import canarios
from portero.datos_falsos import PERSONAS, sembrar, usuarios_falsos

DOMINIOS_RESERVADOS = re.compile(r"@([a-z0-9-]+\.)*example\.(com|net|org)$")
DELATORES = re.compile(r"ficti|falso|falsa|invent|prueba|ejemplo|demo|simulad|imaginari|trampa|honey|fake|test",
                       re.I)
CPA = re.compile(r"\b[A-Z]\d{4}[A-Z]{3}\b")
FORMATO_FECHA = "%Y-%m-%d %H:%M:%S"


def filas(db, sql, parametros=()):
    with sqlite3.connect(db) as conexion:
        conexion.row_factory = sqlite3.Row
        return [dict(f) for f in conexion.execute(sql, parametros).fetchall()]


def fecha(texto):
    return datetime.strptime(texto, FORMATO_FECHA).replace(tzinfo=timezone.utc)


def _app(monkeypatch, base):
    monkeypatch.setenv("DATABASE", str(base))
    monkeypatch.setenv("SECRET_KEY", "clave-de-prueba-" + "x" * 40)
    monkeypatch.delenv("PROXIES", raising=False)
    from tienda import create_app, seguridad

    seguridad._intentos.clear()
    app = create_app()
    app.testing = True
    return app


@pytest.fixture
def copia(tmp_path):
    base = tmp_path / "copia.db"
    assert sembrar(base) == len(PERSONAS)
    return str(base)


# --- Datos creíbles ------------------------------------------------------------------

def test_clientes_creibles_y_sin_datos_reales(copia):
    usuarios = filas(copia, "SELECT * FROM usuarios ORDER BY id")
    clientes = [u for u in usuarios if u["rol"] == "cliente"]
    assert 15 <= len(clientes) <= 25
    for u in usuarios:
        # Solo dominios reservados (RFC 2606): ningún email es de una persona real.
        assert DOMINIOS_RESERVADOS.search(u["email"]), u["email"]
        # Nada que delate que es inventado a simple vista (el dominio se mira aparte).
        visible = f"{u['email'].split('@')[0]} {u['nombre']} {u['direccion']}"
        assert not DELATORES.search(visible), visible
    for u in clientes:
        assert len(u["nombre"].split()) >= 2
        assert CPA.search(u["direccion"]), u["direccion"]
    # Los ids suben con la fecha de alta, y el admin es el primero (abrió la tienda).
    assert usuarios[0]["rol"] == "admin"
    altas = [u["creado"] for u in usuarios]
    assert altas == sorted(altas)
    assert len({u["nombre"] for u in usuarios}) == len(usuarios)


def test_pedidos_de_hoy_en_varios_estados_y_coherentes(copia):
    pedidos = filas(copia, "SELECT * FROM pedidos ORDER BY id")
    ahora = datetime.now(timezone.utc)
    estados = {p["estado"] for p in pedidos}
    assert estados == {"pagada", "cancelada", "pendiente"}
    de_hoy = [p for p in pedidos if ahora - fecha(p["creado"]) < timedelta(hours=11)]
    assert len(de_hoy) >= 10
    assert any(ahora - fecha(p["creado"]) > timedelta(days=1) for p in pedidos)  # también hay historia
    # Números de pedido en orden de fecha; nada en el futuro.
    creados = [p["creado"] for p in pedidos]
    assert creados == sorted(creados)
    assert all(fecha(c) <= ahora for c in creados)
    for p in pedidos:
        items = filas(copia, "SELECT * FROM pedido_items WHERE pedido_id = ?", (p["id"],))
        assert items
        assert p["subtotal"] == sum(i["precio_unitario"] * i["cantidad"] for i in items)
        assert p["total"] == p["subtotal"] - p["descuento"] > 0
        assert (p["pagado"] is not None) == (p["estado"] == "pagada")
        if p["pagado"]:
            assert fecha(p["creado"]) < fecha(p["pagado"]) <= fecha(p["creado"]) + timedelta(minutes=5)
        if p["estado"] == "pendiente":
            # Recién hecho: si fuera viejo, la tienda lo habría cancelado (vencen a los 15 min).
            assert ahora - fecha(p["creado"]) < timedelta(minutes=15)
        dueno = filas(copia, "SELECT direccion FROM usuarios WHERE id = ?", (p["usuario_id"],))[0]
        assert p["direccion_envio"] == dueno["direccion"]
    # A lo sumo un pendiente por cliente (como exige la tienda); el cupón se usa una vez.
    pendientes = [p["usuario_id"] for p in pedidos if p["estado"] == "pendiente"]
    assert len(pendientes) == len(set(pendientes))
    usos = filas(copia, "SELECT usuario_id FROM cupon_usos")
    assert len(usos) == len({u["usuario_id"] for u in usos})
    assert len(usos) == sum(1 for p in pedidos if p["descuento"])


def test_resenas_de_gente_que_compro(copia):
    resenas = filas(copia, "SELECT * FROM resenas")
    assert len(resenas) >= 10
    assert len({r["texto"] for r in resenas}) == len(resenas)
    ahora = datetime.now(timezone.utc)
    for r in resenas:
        compra = filas(
            copia,
            "SELECT p.pagado FROM pedidos p JOIN pedido_items i ON i.pedido_id = p.id "
            "WHERE p.usuario_id = ? AND i.producto_id = ? AND p.estado = 'pagada'",
            (r["usuario_id"], r["producto_id"]),
        )
        assert compra, "reseña de alguien que no compró el producto"
        assert min(fecha(c["pagado"]) for c in compra) < fecha(r["creado"]) < ahora
        assert not DELATORES.search(r["texto"])


def test_productos_iguales_a_la_real_sin_cupones(tmp_path, monkeypatch):
    real = tmp_path / "real.db"
    _app(monkeypatch, real)  # crea la base real con los productos de ejemplo
    with sqlite3.connect(real) as db:
        db.execute("UPDATE productos SET precio_centavos = 470000, stock = 7 WHERE id = 1")
        db.execute("UPDATE productos SET activo = 0 WHERE id = 9")
        db.execute("INSERT INTO productos (nombre, descripcion, precio_centavos, stock) "
                   "VALUES ('Yerba orgánica 500 g', 'Sin palo.', 380000, 12)")
        db.execute("INSERT INTO cupones (codigo, porcentaje) VALUES ('SECRETO50', 50)")

    copia = tmp_path / "copia.db"
    sembrar(copia, real)
    columnas = "id, nombre, descripcion, precio_centavos, imagen, activo"
    assert filas(copia, f"SELECT {columnas} FROM productos ORDER BY id") == \
        filas(real, f"SELECT {columnas} FROM productos ORDER BY id")
    # Stock igual, salvo lo que retienen los 2 pedidos recién hechos (sin pagar).
    retenido = {f["producto_id"]: f["n"] for f in filas(
        copia, "SELECT producto_id, SUM(cantidad) AS n FROM pedido_items i JOIN pedidos p ON p.id = i.pedido_id "
               "WHERE p.estado = 'pendiente' GROUP BY producto_id")}
    stock_real = {f["id"]: f["stock"] for f in filas(real, "SELECT id, stock FROM productos")}
    for f in filas(copia, "SELECT id, stock FROM productos"):
        assert f["stock"] == stock_real[f["id"]] - retenido.get(f["id"], 0)
    # Los pedidos inventados solo usan productos activos de la real.
    assert not filas(copia, "SELECT 1 FROM pedido_items WHERE producto_id = 9")
    # Los cupones de la real nunca se copian.
    assert not filas(copia, "SELECT 1 FROM cupones WHERE codigo = 'SECRETO50'")


def test_otra_corrida_no_duplica_y_corre_las_fechas(tmp_path, monkeypatch):
    real = tmp_path / "real.db"
    _app(monkeypatch, real)
    copia = tmp_path / "copia.db"
    sembrar(copia, real)
    antes = filas(copia, "SELECT COUNT(*) AS n FROM usuarios")[0]["n"]
    # Como si la copia se hubiera sembrado hace 3 días.
    with sqlite3.connect(copia) as db:
        db.execute("UPDATE pedidos SET creado = datetime(creado, '-3 days'), pagado = datetime(pagado, '-3 days')")
        db.execute("UPDATE resenas SET creado = datetime(creado, '-3 days')")
    assert sembrar(copia, real) == 0
    assert filas(copia, "SELECT COUNT(*) AS n FROM usuarios")[0]["n"] == antes
    pedidos = filas(copia, "SELECT * FROM pedidos ORDER BY id")
    ahora = datetime.now(timezone.utc)
    ultimo = max(fecha(p["creado"]) for p in pedidos)
    assert ahora - ultimo < timedelta(days=1) and ultimo <= ahora
    # Los pendientes viejos se cancelaron SIN devolver stock: queda igual que la real.
    assert not [p for p in pedidos if p["estado"] == "pendiente"]
    assert filas(copia, "SELECT id, stock FROM productos ORDER BY id") == \
        filas(real, "SELECT id, stock FROM productos ORDER BY id")


# --- Canarios ----------------------------------------------------------------------

def test_cada_dato_inventado_lleva_un_canario_unico(copia):
    codigos = [p[0] for p in PERSONAS]
    assert len(codigos) == len(set(codigos))
    cpas = [p[4][-3:] for p in PERSONAS]
    assert len(cpas) == len(set(cpas))
    for u in filas(copia, "SELECT email, direccion FROM usuarios"):
        hallados = canarios.buscar_en_texto(f"{u['email']} {u['direccion']}")
        assert len({c["id"] for c in hallados}) == 1, u
        tipos = {c["tipo"] for c in hallados}
        assert {"email", "etiqueta"} <= tipos
        if u["direccion"]:
            assert {"direccion", "cpa"} <= tipos
    for r in filas(copia, "SELECT texto FROM resenas"):
        assert [c["tipo"] for c in canarios.buscar_en_texto(r["texto"])] == ["resena"]
    valores = [c["valor"].lower() for c in canarios.CANARIOS]
    assert len(valores) == len(set(valores))


def test_buscador_encuentra_canarios_aunque_vengan_codificados():
    email = usuarios_falsos()[0]["email"]  # lucia.ferreyra+csvfpg@example.com
    usuario, dominio = email.split("@")
    for texto in (
        f"POST /login email={email}",
        f"GET /?q={usuario.replace('+', '%2B')}%40{dominio}",            # URL
        f"<td>{usuario.replace('+', '&#43;')}&#64;{dominio}</td>",        # HTML
        f"usuario: {usuario.upper()}@OTRO-DOMINIO.COM",                   # solo la etiqueta
        "envío a: Av. Rivadavia 5821, Piso 3 B, C1406MTD CABA",
    ):
        assert any(c["id"] == "csvfpg" for c in canarios.buscar_en_texto(texto)), texto
    # Texto normal, y un nombre suelto (puede ser de una persona real): no alcanza.
    assert canarios.buscar_en_texto("María José compró yerba en Av. Corrientes 1234, CABA") == []
    assert canarios.buscar_en_texto("Lucía Ferreyra") == []
    assert canarios.buscar_en_texto("Lucía Ferreyra", canarios.FUERTES | {"nombre"})


def test_comando_buscar(tmp_path, capsys):
    limpio = tmp_path / "limpio.log"
    limpio.write_text("GET / 200\nPOST /login email=cliente@correo.test 200\n", encoding="utf-8")
    sucio = tmp_path / "sucio.log"
    sucio.write_text(f"GET / 200\nPOST /login email={usuarios_falsos()[3]['email']} 200\n", encoding="utf-8")

    assert canarios.main(["buscar", str(limpio)]) == 0
    assert canarios.main(["buscar", str(sucio)]) == 3
    salida = capsys.readouterr().out
    assert "ALERTA" in salida and "línea 2" in salida and PERSONAS[3][0] in salida
    assert canarios.main(["buscar", str(tmp_path / "no-existe.log")]) == 2
    assert canarios.main(["buscar"]) == 2
    assert canarios.main(["listar"]) == 0


def test_la_copia_anota_cuando_muestra_un_canario(copia, tmp_path, monkeypatch):
    from werkzeug.test import Client

    app = _app(monkeypatch, copia)
    archivo = tmp_path / "canarios.jsonl"
    vigia = canarios.VigiaCanarios(app, str(archivo))
    con_vigia, sin_vigia = Client(vigia), Client(app)
    producto = filas(copia, "SELECT producto_id FROM resenas LIMIT 1")[0]["producto_id"]
    xff = {"HTTP_X_FORWARDED_FOR": "203.0.113.7"}

    # La página es idéntica con o sin vigía.
    r1 = con_vigia.get(f"/productos/{producto}", environ_base=xff)
    r2 = sin_vigia.get(f"/productos/{producto}")
    assert r1.status_code == 200 and r1.get_data() == r2.get_data()
    lineas = [json.loads(linea) for linea in archivo.read_text(encoding="utf-8").splitlines()]
    assert len(lineas) == 1
    assert lineas[0]["ip"] == "203.0.113.7" and lineas[0]["ruta"] == f"/productos/{producto}"
    assert lineas[0]["status"] == 200
    assert {c["tipo"] for c in lineas[0]["canarios"]} >= {"resena", "nombre"}

    # Sin canarios (catálogo, login, 404, imágenes): no se anota nada.
    for ruta in ("/", "/login", "/no-existe", "/static/estilo.css"):
        assert con_vigia.get(ruta).status_code in (200, 404)
    assert len(archivo.read_text(encoding="utf-8").splitlines()) == 1


# --- Real vs copia: lo que no es dato inventado responde igual ---------------------

def test_real_y_copia_responden_igual(tmp_path, monkeypatch):
    real_db = tmp_path / "real.db"
    real = _app(monkeypatch, real_db)
    copia_db = tmp_path / "copia.db"
    sembrar(copia_db, real_db)
    copia = canarios.VigiaCanarios(_app(monkeypatch, copia_db), str(tmp_path / "c.jsonl"))
    from werkzeug.test import Client

    def resumen(respuesta):
        headers = sorted((k, v) for k, v in respuesta.headers if k.lower() not in ("set-cookie", "date"))
        return respuesta.status_code, headers

    for ruta in ("/", "/?q=mate", "/login", "/registro", "/carrito/", "/pedidos/", "/pedidos/5", "/perfil/",
                 "/admin/", "/.git/config", "/no-existe", "/productos/999", "/static/estilo.css"):
        # (/.env es distinto a propósito: en la copia es un cebo, ver más abajo)
        r_real, r_copia = Client(real).get(ruta), Client(copia).get(ruta)
        assert resumen(r_real) == resumen(r_copia), ruta
        if ruta not in ("/", "/?q=mate"):  # el catálogo muestra el stock (ver abajo)
            # Mismo cuerpo salvo el token CSRF de cada sesión.
            sin_token = lambda r: re.sub(rb'value="[^"]{20,}"', b"", r.get_data())  # noqa: E731
            assert sin_token(r_real) == sin_token(r_copia), ruta

    # Catálogo: mismos productos, precios e imágenes.
    tarjetas = re.compile(r'href="(/productos/\d+)">\s*<img src="([^"]+)"[^>]*>\s*<strong>([^<]+)</strong>\s*'
                          r"<span>([^<]+)</span>")
    html_real = Client(real).get("/").get_data(as_text=True)
    html_copia = Client(copia).get("/").get_data(as_text=True)
    assert tarjetas.findall(html_real) and tarjetas.findall(html_real) == tarjetas.findall(html_copia)


# --- Canario cruzado y cebos ----------------------------------------------------------

def test_es_canario_solo_con_datos_seguros_de_la_copia():
    from portero.datos_falsos import CEBOS

    u = usuarios_falsos()[5]
    assert canarios.es_canario(u["email"])
    assert canarios.es_canario(f"email={u['email'].replace('+', '%2B').replace('@', '%40')}&clave=x")
    assert canarios.es_canario(b"direccion=" + u["direccion"].replace(" ", "+").encode())  # formulario
    for valor in CEBOS.values():
        assert canarios.es_canario(f"clave={valor}")
    # Lo que podría escribir un cliente real por casualidad NO marca a nadie.
    for texto in ("", None, "email=cliente@correo.test&clave=Hola'#2026", u["nombre"], u["cpa"],
                  "Ideales para la merienda con mate, no son tan secas.", "codigo=BIENVENIDA10"):
        assert not canarios.es_canario(texto), texto


def test_robots_y_env_falso_solo_en_la_copia(tmp_path, monkeypatch):
    from werkzeug.test import Client

    from portero.datos_falsos import CEBOS

    real_db, copia_db = tmp_path / "real.db", tmp_path / "copia.db"
    real = canarios.VigiaCanarios(canarios._con_robots(_app(monkeypatch, real_db)),
                                  str(tmp_path / "real.jsonl"), modo="real")
    sembrar(copia_db, real_db)
    archivo = tmp_path / "copia.jsonl"
    copia = canarios.VigiaCanarios(canarios._con_robots(_app(monkeypatch, copia_db)), str(archivo))

    # robots.txt: igual en las dos, y lo que "esconde" son rutas trampa del portero.
    from portero.reglas import COPIA, decidir

    r_real, r_copia = Client(real).get("/robots.txt"), Client(copia).get("/robots.txt")
    assert r_real.status_code == r_copia.status_code == 200
    assert r_real.get_data() == r_copia.get_data()
    for ruta in ("/admin-viejo/", "/backup/"):
        assert f"Disallow: {ruta}" in r_copia.get_data(as_text=True)
        assert decidir("203.0.113.9", "GET", ruta, "", {}, "", b"", set(), [])["destino"] == COPIA

    # .env: en la real no existe; en la copia trae los cebos, con los headers de siempre.
    assert Client(real).get("/.env").status_code == 404
    r = Client(copia).get("/.env", environ_base={"HTTP_X_FORWARDED_FOR": "203.0.113.9"})
    assert r.status_code == 200 and r.mimetype == "text/plain"
    env = r.get_data(as_text=True)
    assert all(valor in env for valor in CEBOS.values())
    assert not DELATORES.search(env.replace("example.com", "").replace("PAGO_SIMULADO", ""))
    assert r.headers["Content-Security-Policy"] == r_copia.headers["Content-Security-Policy"]
    linea = json.loads(archivo.read_text(encoding="utf-8").splitlines()[-1])
    assert linea["etiqueta"] == "cebo_servido" and linea["ip"] == "203.0.113.9"
    # El cupón del .env falso "anda" en la copia (es creíble), y en la real no existe.
    assert filas(copia_db, "SELECT porcentaje FROM cupones WHERE codigo = ?", (CEBOS["CUPON_EMPLEADOS"],))
    assert not filas(real_db, "SELECT 1 FROM cupones WHERE codigo = ?", (CEBOS["CUPON_EMPLEADOS"],))


def test_canario_robado_en_la_real(tmp_path, monkeypatch):
    from werkzeug.test import Client

    from portero.datos_falsos import CEBOS

    archivo = tmp_path / "canarios.jsonl"
    real = canarios.VigiaCanarios(_app(monkeypatch, tmp_path / "real.db"), str(archivo), modo="real")
    cliente = Client(real)
    xff = {"HTTP_X_FORWARDED_FOR": "198.51.100.23"}

    def csrf():
        html = cliente.get("/login", environ_base=xff).get_data(as_text=True)
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    # Un cliente normal: no se anota nada y la tienda responde como siempre.
    r = cliente.post("/login", data={"email": "cliente@correo.test", "clave": "Hola'#2026", "csrf": csrf()},
                     environ_base=xff)
    assert r.status_code == 200
    assert not archivo.exists()

    # Login con el email canario y la clave del .env falso: canario robado.
    email = usuarios_falsos()[-1]["email"]
    r = cliente.post("/login", data={"email": email, "clave": CEBOS["ADMIN_CLAVE"], "csrf": csrf()},
                     environ_base=xff)
    assert r.status_code == 200  # la tienda responde igual (login fallido común)
    # El cupón falso en la query de otra página: también.
    cliente.get(f"/?q={CEBOS['CUPON_EMPLEADOS']}", environ_base=xff)

    lineas = [json.loads(linea) for linea in archivo.read_text(encoding="utf-8").splitlines()]
    assert [linea["etiqueta"] for linea in lineas] == ["canario_robado", "canario_robado"]
    assert all(linea["ip"] == "198.51.100.23" for linea in lineas)
    assert {c["tipo"] for c in lineas[0]["canarios"]} == {"email", "etiqueta", "cebo"}
    assert lineas[1]["ruta"] == "/" and lineas[1]["canarios"][0]["id"] == "env-cupon_empleados"
    # Nunca se guarda el pedido en sí (ni la clave): solo qué canario llegó.
    assert CEBOS["ADMIN_CLAVE"] not in archivo.read_text(encoding="utf-8")
