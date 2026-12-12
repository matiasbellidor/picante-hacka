"""Una prueba por cada hallazgo que entregue Faraday (ver TRIAJE.md).

Cómo usar este archivo:
1. Por cada hallazgo de Faraday, copiar la plantilla de abajo y completarla.
2. Nombrar la prueba `test_faraday_<numero>_<algo_corto>` (ej.: test_faraday_1_login_con_sqli_no_entra).
3. Correr SOLO esa prueba primero y ver que FALLA (rojo) contra el código viejo:
       pytest -q tests/test_faraday.py -k faraday_1
4. Arreglar el código (en el archivo que corresponda, avisando si no es el propio).
5. Correr la prueba de nuevo: tiene que pasar (verde).
6. Correr toda la suite antes de pushear: pytest -q

Las ayudas (`login`, `post`, `agregar`, `checkout`, `consultar`, `logueado`, clientes
`cliente_a`, `cliente_b`, `admin`, `anon`) están en `tests/conftest.py` — no reinventar
nada de ahí, importar de `conftest` como en `tests/test_seguridad.py`.
"""

import io
import json
import os

from conftest import (
    CLAVE,
    DIRECCION_A,
    DIRECCION_B,
    agregar,
    aplicar_cupon,
    checkout,
    comprar,
    consultar,
    crear_admin,
    ejecutar,
    estado_pedido,
    login,
    logout,
    logueado,
    pagar_simulado,
    post,
    productos_con_stock,
    registrar,
    token,
)

# --- Plantilla (copiar y completar por cada hallazgo de Faraday) -------------------
#
# def test_faraday_N_nombre_corto(app, anon, cliente_a, cliente_b, admin):
#     """
#     Hallazgo #N de Faraday: <nombre del hallazgo>.
#     Gravedad: <Critical/High/Medium/Low/Info>.
#     Ruta y payload: <POST /ruta, campo=valor>.
#     Qué lograba el ataque: <en una frase>.
#     """
#     # 1. Reproducir el ataque exactamente como lo hizo Faraday.
#     respuesta = ...
#
#     # 2. Afirmar que el ataque NO logra lo que logró en el reporte.
#     assert ...
#
#     # 3. Si corresponde, afirmar que la operación normal sigue funcionando
#     #    (que el arreglo no rompió nada para un usuario real).
#     assert ...


# === Ayudas de este archivo =========================================================

ADMIN_EMAIL, ADMIN_CLAVE = "admin@tienda.test", "clave-admin-larga-123"  # las de crear_admin
ID_GIGANTE = "999999999999999999999"

# Imágenes REALES chiquitas (2x2 píxeles), hechas con Pillow una vez y pegadas acá.
PNG_REAL = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000002000000020802000000fdd49a73000000164944415478"
    "9c63943b21c7c0c0c0c4c0c0c0c0c000000c5a01088dc933e70000000049454e44ae426082"
)
WEBP_REAL = bytes.fromhex(
    "524946463800000057454250565038202c0000009001009d012a0200020001402625a00274ba0003"
    "9800fef936cfff7b05ffb8cfffb8cffeb77d778b49480000"
)
JPEG_REAL = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300100b0c0e0c0a100e0d0e1211101318281a"
    "181616183123251d283a333d3c3933383740485c4e404457453738506d51575f626768673e4d71797064"
    "785c656763ffdb0043011112121815182f1a1a2f634238426363636363636363636363636363636363636363"
    "636363636363636363636363636363636363636363636363636363ffc00011080002000203012200021101"
    "031101ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b51000"
    "02010303020403050504040000017d01020300041105122131410613516107227114328191a1082342b1"
    "c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a5354555657"
    "58595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8"
    "a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4"
    "f5f6f7f8f9faffc4001f0100030101010101010101010000000000000102030405060708090a0bffc400b5"
    "1100020102040403040705040400010277000102031104052131061241510761711322328108144291a1"
    "b1c109233352f0156272d10a162434e125f11718191a262728292a35363738393a434445464748494a5354"
    "55565758595a636465666768696a737475767778797a82838485868788898a92939495969798999aa2a3"
    "a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9"
    "eaf2f3f4f5f6f7f8f9faffda000c03010002110311003f00c7a28a2b84fa83ffd9"
)


def copia_de_sesion(app, cliente):
    """Otro navegador con la MISMA cookie (lo que tiene quien la robó) y el token CSRF de esa cookie."""
    copia = app.test_client()
    copia.set_cookie("session", cliente.get_cookie("session").value)
    with cliente.session_transaction() as sesion:
        csrf = sesion["csrf"]
    return copia, csrf


def va_al_login(respuesta):
    return respuesta.status_code == 302 and "/login" in respuesta.headers["Location"]


def stock(app, producto_id):
    return consultar(app, "SELECT stock FROM productos WHERE id = ?", (producto_id,))[0]["stock"]


def producto_por_nombre(app, nombre):
    return consultar(app, "SELECT id, stock FROM productos WHERE nombre = ?", (nombre,))[0]


def vencer(app, pedido_id, minutos=16):
    """Hace de cuenta que el pedido se creó hace `minutos` minutos (sin esperar de verdad)."""
    ejecutar(app, "UPDATE pedidos SET creado = datetime('now', ?) WHERE id = ?", (f"-{minutos} minutes", pedido_id))


def aviso_firmado(app, pedido_id):
    """El aviso que mandaría la pasarela real, con firma válida y el monto justo."""
    from tienda.pedidos import firmar

    total = consultar(app, "SELECT total FROM pedidos WHERE id = ?", (pedido_id,))[0]["total"]
    cuerpo = json.dumps({"pedido_id": pedido_id, "monto": total, "estado": "aprobado"}).encode()
    with app.app_context():
        return cuerpo, firmar(cuerpo)


def subir_producto(admin, nombre, contenido, archivo):
    datos = {"nombre": nombre, "descripcion": "desc", "precio": "100", "stock": "5",
             "imagen": (io.BytesIO(contenido), archivo)}
    return post(admin, "/admin/productos/nuevo", datos, content_type="multipart/form-data")


def archivos_subidos(app):
    carpeta = app.config["CARPETA_SUBIDAS"]
    return sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []


# === A. Cookie de sesión viva después del logout (#1, #4, #6, #12) =================

def test_faraday_1_cookie_admin_vieja_no_reactiva_productos(app, admin):
    """
    Hallazgo #1 de Faraday: la cookie del ADMIN sigue sirviendo después del logout.
    Gravedad: Critical.
    Ruta y payload: POST /admin/productos/<id>/reactivar, csrf=<token de la cookie vieja>.
    Qué lograba el ataque: con una cookie copiada, cambiar la tienda aunque el admin cerró sesión.
    """
    producto = productos_con_stock(app)[0]["id"]
    ejecutar(app, "UPDATE productos SET activo = 0 WHERE id = ?", (producto,))
    copia, csrf = copia_de_sesion(app, admin)
    assert copia.get("/admin/").status_code == 200  # antes del logout la copia anda (control)

    logout(admin)
    respuesta = copia.post(f"/admin/productos/{producto}/reactivar", data={"csrf": csrf})

    assert va_al_login(respuesta)
    assert consultar(app, "SELECT activo FROM productos WHERE id = ?", (producto,))[0]["activo"] == 0

    # El admin de verdad vuelve a entrar y sí puede reactivar.
    login(admin, ADMIN_EMAIL, ADMIN_CLAVE)
    assert post(admin, f"/admin/productos/{producto}/reactivar").status_code == 302
    assert consultar(app, "SELECT activo FROM productos WHERE id = ?", (producto,))[0]["activo"] == 1


def test_faraday_4_cookies_de_cliente_y_admin_mueren_con_el_logout(app, cliente_a, admin):
    """
    Hallazgo #4 de Faraday: las cookies (cliente y admin) siguen válidas tras el logout.
    Gravedad: High.
    Ruta y payload: GET /carrito/, GET /admin/, POST /carrito/agregar con la cookie vieja.
    Qué lograba el ataque: seguir usando la cuenta de otro aunque él cerró sesión.
    """
    copia_cliente, csrf_cliente = copia_de_sesion(app, cliente_a)
    copia_admin, _ = copia_de_sesion(app, admin)
    logout(cliente_a)
    logout(admin)

    # Primero el POST: la cookie robada trae su token CSRF, así que el CSRF no lo frena.
    producto = productos_con_stock(app)[0]["id"]
    respuesta = copia_cliente.post("/carrito/agregar", data={"csrf": csrf_cliente, "producto_id": producto, "cantidad": 1})
    assert va_al_login(respuesta)
    assert consultar(app, "SELECT * FROM carrito_items") == []
    assert va_al_login(copia_cliente.get("/carrito/"))
    assert va_al_login(copia_admin.get("/admin/"))


def test_faraday_6_cookie_admin_vieja_no_abre_ni_guarda_editar(app, admin):
    """
    Hallazgo #6 de Faraday: la cookie vieja del ADMIN abre /admin/productos/<id>/editar.
    Gravedad: High.
    Ruta y payload: GET y POST /admin/productos/<id>/editar con la cookie de antes del logout.
    Qué lograba el ataque: ver y cambiar productos (precio, stock) con una sesión cerrada.
    """
    producto = productos_con_stock(app)[0]
    copia, csrf = copia_de_sesion(app, admin)
    logout(admin)

    # Primero el POST: la cookie robada trae su token CSRF, así que el CSRF no lo frena.
    respuesta = copia.post(f"/admin/productos/{producto['id']}/editar",
                           data={"csrf": csrf, "nombre": "Hackeado", "descripcion": "", "precio": "1", "stock": "0"})
    assert va_al_login(respuesta)
    assert va_al_login(copia.get(f"/admin/productos/{producto['id']}/editar"))
    despues = consultar(app, "SELECT nombre, precio_centavos FROM productos WHERE id = ?", (producto["id"],))[0]
    assert despues == {"nombre": producto["nombre"], "precio_centavos": producto["precio_centavos"]}


def test_faraday_12_cookie_de_cliente_vieja_no_ve_sus_datos(app, cliente_a):
    """
    Hallazgo #12 de Faraday: la sesión no se anula en el servidor al hacer logout.
    Gravedad: Medium.
    Ruta y payload: GET /pedidos/ y /perfil/ con la cookie del cliente de antes del logout.
    Qué lograba el ataque: ver pedidos y dirección del cliente después de que salió.
    """
    copia, _ = copia_de_sesion(app, cliente_a)
    logout(cliente_a)

    assert va_al_login(copia.get("/pedidos/"))
    perfil = copia.get("/perfil/")
    assert va_al_login(perfil) and DIRECCION_A not in perfil.get_data(as_text=True)

    # El cliente vuelve a entrar sin problema.
    login(cliente_a, "a@prueba.test")
    assert logueado(cliente_a)


# === B. Pasarela simulada = pagar gratis (#5, #9) =================================

def test_faraday_5_pago_simulado_apagado_da_404(app, cliente_a):
    """
    Hallazgo #5 de Faraday: la pasarela simulada estaba prendida en producción.
    Gravedad: High.
    Ruta y payload: POST /pedidos/<id>/pagar-simulado, csrf=<token>.
    Qué lograba el ataque: marcar un pedido como pagado sin pagar.
    """
    pedido_id = comprar(cliente_a, app)
    app.config["PAGO_SIMULADO"] = False

    assert pagar_simulado(cliente_a, pedido_id).status_code == 404
    assert estado_pedido(app, pedido_id) == "pendiente"


def test_faraday_9_pago_simulado_viene_apagado_por_defecto(app, cliente_a, monkeypatch):
    """
    Hallazgo #9 de Faraday [NEEDS RETEST]: pasarela simulada en producción (pagar gratis).
    Gravedad: High.
    Ruta y payload: POST /pedidos/<id>/pagar-simulado en una tienda SIN la variable PAGO_SIMULADO.
    Qué lograba el ataque: lo mismo que el #5; acá se prueba que sin configurar nada viene apagada.
    """
    pedido_id = comprar(cliente_a, app)
    monkeypatch.delenv("PAGO_SIMULADO", raising=False)
    from tienda import create_app

    produccion = create_app()  # misma base y misma SECRET_KEY, sin PAGO_SIMULADO
    assert produccion.config["PAGO_SIMULADO"] is False
    navegador = produccion.test_client()
    navegador.set_cookie("session", cliente_a.get_cookie("session").value)
    with cliente_a.session_transaction() as sesion:
        csrf = sesion["csrf"]

    assert navegador.post(f"/pedidos/{pedido_id}/pagar-simulado", data={"csrf": csrf}).status_code == 404
    assert estado_pedido(app, pedido_id) == "pendiente"


# === C. Acaparar stock con pedidos que no vencen (#2, #3, #7, #8, #11) ============

def test_faraday_2_acaparar_todo_el_stock_no_dura_mas_de_15_minutos(app, cliente_a, anon):
    """
    Hallazgo #2 de Faraday: se lleva TODO el stock de un producto en un pedido sin pagar,
    lo retiene para siempre y después lo "paga" cuando quiere.
    Gravedad: High.
    Ruta y payload: POST /carrito/agregar cantidad=<todo el stock>, POST /pedidos/checkout,
    y 16 minutos después POST /pedidos/<id>/pagar-simulado (sin pasar por otras páginas).
    Qué lograba el ataque: dejar el producto "sin stock" para todos y quedárselo gratis.
    """
    termo = producto_por_nombre(app, "Termo 1 L")
    agregar(cliente_a, termo["id"], termo["stock"])
    pedido_id = checkout(cliente_a)
    assert pedido_id is not None and stock(app, termo["id"]) == 0  # el pedido retiene el stock...

    vencer(app, pedido_id, minutos=16)
    pagar_simulado(cliente_a, pedido_id)

    # ...pero solo 15 minutos: no se pudo pagar, se canceló y el stock volvió para todos.
    assert estado_pedido(app, pedido_id) == "cancelada"
    assert stock(app, termo["id"]) == termo["stock"]
    assert "sin stock" not in anon.get(f"/productos/{termo['id']}").get_data(as_text=True)


def test_faraday_3_un_pedido_no_se_lleva_el_stock_de_varios_productos(app, cliente_a):
    """
    Hallazgo #3 de Faraday: en UN solo pedido se lleva todo el stock de varios productos.
    Gravedad: High.
    Ruta y payload: POST /carrito/agregar producto 2 cantidad=15 y producto 10 cantidad=18,
    POST /pedidos/checkout.
    Qué lograba el ataque: dejar sin stock muchos productos a la vez con una sola cuenta.
    """
    mate = producto_por_nombre(app, "Mate de calabaza")  # stock 15
    miel = producto_por_nombre(app, "Miel pura 500 g")  # stock 18
    agregar(cliente_a, mate["id"], mate["stock"])
    agregar(cliente_a, miel["id"], miel["stock"])  # 15 + 18 = 33 > tope de 20 unidades
    pedido_id = checkout(cliente_a)

    unidades = consultar(app, "SELECT COALESCE(SUM(cantidad), 0) AS n FROM pedido_items WHERE pedido_id = ?",
                         (pedido_id,))[0]["n"]
    assert unidades <= 20
    assert stock(app, miel["id"]) == miel["stock"]  # el segundo producto sigue a la venta

    # Control: una compra normal (dentro del tope) sí se puede pagar.
    assert estado_pedido(app, pedido_id) == "pendiente"
    pagar_simulado(cliente_a, pedido_id)
    assert estado_pedido(app, pedido_id) == "pagada"


def test_faraday_7_pedido_vencido_no_se_paga_por_el_webhook(app, cliente_a, anon):
    """
    Hallazgo #7 de Faraday [NEEDS RETEST]: misma cadena que el #2, por la ruta de la pasarela real.
    Gravedad: High.
    Ruta y payload: POST /pedidos/webhook-pago con aviso firmado de un pedido de hace 16 minutos.
    Qué lograba el ataque: confirmar el pago de un pedido que ya tendría que haber vencido.
    """
    termo = producto_por_nombre(app, "Termo 1 L")
    agregar(cliente_a, termo["id"], termo["stock"])
    pedido_id = checkout(cliente_a)
    vencer(app, pedido_id, minutos=16)

    cuerpo, firma = aviso_firmado(app, pedido_id)
    assert anon.post("/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firma}).status_code == 400
    assert estado_pedido(app, pedido_id) == "cancelada"
    assert stock(app, termo["id"]) == termo["stock"]


def test_faraday_8_tope_de_unidades_tambien_en_el_checkout(app, cliente_a):
    """
    Hallazgo #8 de Faraday [NEEDS RETEST]: acaparar varios productos en un pedido (como el #3).
    Gravedad: High.
    Ruta y payload: carrito con 15 + 18 unidades metido "por atrás" (sin pasar por
    /carrito/agregar), y POST /pedidos/checkout.
    Qué lograba el ataque: lo mismo que el #3; acá se prueba que el checkout también pone el tope.
    """
    mate = producto_por_nombre(app, "Mate de calabaza")
    miel = producto_por_nombre(app, "Miel pura 500 g")
    usuario = consultar(app, "SELECT id FROM usuarios WHERE email = 'a@prueba.test'")[0]["id"]
    for producto in (mate, miel):
        ejecutar(app, "INSERT INTO carrito_items (usuario_id, producto_id, cantidad) VALUES (?, ?, ?)",
                 (usuario, producto["id"], producto["stock"]))

    assert checkout(cliente_a) is None
    assert consultar(app, "SELECT id FROM pedidos") == []
    assert stock(app, mate["id"]) == mate["stock"] and stock(app, miel["id"]) == miel["stock"]


def test_faraday_11_pagar_simulado_rechaza_pedido_vencido(app, cliente_a):
    """
    Hallazgo #11 de Faraday: el vencimiento (PEDIDO_VENCE_MINUTOS) no se aplicaba al pagar.
    Gravedad: Medium.
    Ruta y payload: POST /pedidos/<id>/pagar-simulado 16 minutos después del checkout.
    Qué lograba el ataque: pagar (y quedarse el stock) un pedido que ya había vencido.
    """
    producto = productos_con_stock(app)[0]["id"]
    inicial = stock(app, producto)
    agregar(cliente_a, producto, 2)
    vencido = checkout(cliente_a)
    vencer(app, vencido, minutos=app.config["PEDIDO_VENCE_MINUTOS"] + 1)

    pagar_simulado(cliente_a, vencido)
    assert estado_pedido(app, vencido) == "cancelada"
    assert stock(app, producto) == inicial

    # Control: un pedido de hace 14 minutos (todavía vigente) sí se paga.
    agregar(cliente_a, producto, 2)
    vigente = checkout(cliente_a)
    vencer(app, vigente, minutos=14)
    pagar_simulado(cliente_a, vigente)
    assert estado_pedido(app, vigente) == "pagada"
    assert stock(app, producto) == inicial - 2


# === D. Id gigante = error 500 (#14) ===============================================

def test_faraday_14_id_gigante_da_404(app, anon, cliente_a, admin):
    """
    Hallazgo #14 de Faraday: un id de producto gigante rompía la página (500).
    Gravedad: Low.
    Ruta y payload: GET /productos/999999999999999999999 (y el mismo id en otras rutas).
    Qué lograba el ataque: un error interno en vez de "no encontrado".
    """
    assert anon.get(f"/productos/{ID_GIGANTE}").status_code == 404
    assert cliente_a.get(f"/pedidos/{ID_GIGANTE}").status_code == 404
    assert admin.get(f"/admin/productos/{ID_GIGANTE}/editar").status_code == 404
    assert post(admin, f"/admin/productos/{ID_GIGANTE}/reactivar").status_code == 404


# === E. Subida de imágenes del admin (#10, #15, #16) ================================

def test_faraday_10_svg_con_script_rechazado(app, admin, tmp_path):
    """
    Hallazgo #10 de Faraday: no se probó subir un SVG/XML (puede traer script con onload).
    Gravedad: Medium.
    Ruta y payload: POST /admin/productos/nuevo, imagen=test.svg con <svg onload=...>.
    Qué lograba el ataque: guardar en la tienda un archivo que ejecuta JavaScript al abrirlo.
    """
    app.config["CARPETA_SUBIDAS"] = str(tmp_path / "subidas")
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(document.domain)"></svg>'
    intentos = [
        (svg, "test.svg"),
        (b'<?xml version="1.0"?>' + svg, "test.xml"),
        (svg, "test.png"),  # SVG con nombre de imagen
        (svg, "test.svg.jpg"),
        (b"\xff\xd8\xff\xe0" + svg + b"\xff\xd9", "test.jpg"),  # SVG disfrazado de JPEG
        (PNG_REAL[:-12] + svg + PNG_REAL[-12:], "test.png"),  # SVG escondido dentro de un PNG
    ]
    for i, (contenido, nombre) in enumerate(intentos):
        assert subir_producto(admin, f"Malo {i}", contenido, nombre).status_code == 400, nombre

    assert consultar(app, "SELECT id FROM productos WHERE nombre LIKE 'Malo %'") == []
    assert archivos_subidos(app) == []


def test_faraday_15_se_revisa_el_archivo_entero_no_solo_el_principio(app, admin, tmp_path):
    """
    Hallazgo #15 de Faraday: el chequeo de imagen solo miraba los primeros bytes.
    Gravedad: Info.
    Ruta y payload: POST /admin/productos/nuevo con archivos que empiezan bien pero no son imágenes.
    Qué lograba el ataque: guardar cualquier dato con extensión de imagen.
    """
    app.config["CARPETA_SUBIDAS"] = str(tmp_path / "subidas")
    malos = [
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "a.png"),  # principio de PNG y nada más
        (PNG_REAL + b"datos pegados atras", "b.png"),  # PNG real con cola
        (b"\xff\xd8\xff\xe0" + b"\x00" * 64, "c.jpg"),  # principio de JPEG sin final
        (JPEG_REAL + b"cola", "d.jpg"),
        (WEBP_REAL + b"cola", "e.webp"),  # el tamaño ya no coincide con el encabezado
    ]
    for contenido, nombre in malos:
        assert subir_producto(admin, f"Malo {nombre}", contenido, nombre).status_code == 400, nombre
    assert archivos_subidos(app) == []

    # Control: imágenes reales de los tres formatos se aceptan.
    for contenido, nombre in [(PNG_REAL, "ok.png"), (JPEG_REAL, "ok.jpg"), (WEBP_REAL, "ok.webp")]:
        assert subir_producto(admin, f"Bueno {nombre}", contenido, nombre).status_code == 302, nombre
    assert len(consultar(app, "SELECT id FROM productos WHERE nombre LIKE 'Bueno %'")) == 3
    assert len(archivos_subidos(app)) == 3


def test_faraday_16_jpeg_con_script_pegado_rechazado(app, admin, tmp_path):
    """
    Hallazgo #16 de Faraday: aceptó un JPEG con <script> pegado (y que termina en FF D9).
    Gravedad: Info.
    Ruta y payload: POST /admin/productos/nuevo, imagen=polyglot.jpg =
    FF D8 FF E0 + 16 ceros + <script>alert(document.domain)</script> + FF D9.
    Qué lograba el ataque: guardar en /static/subidas un archivo con script adentro.
    """
    app.config["CARPETA_SUBIDAS"] = str(tmp_path / "subidas")
    script = b"<script>alert(document.domain)</script>"
    polyglot = b"\xff\xd8\xff\xe0" + b"\x00" * 16 + script + b"\xff\xd9"  # el archivo exacto de Faraday
    escondido = JPEG_REAL[:-2] + script.upper() + JPEG_REAL[-2:]  # JPEG real con script antes del final

    assert subir_producto(admin, "Malo 1", polyglot, "polyglot.jpg").status_code == 400
    assert subir_producto(admin, "Malo 2", escondido, "foto.jpg").status_code == 400
    assert consultar(app, "SELECT id FROM productos WHERE nombre LIKE 'Malo %'") == []
    assert archivos_subidos(app) == []

    # Control: el JPEG real se guarda tal cual, con nombre al azar.
    assert subir_producto(admin, "Bueno", JPEG_REAL, "foto.jpg").status_code == 302
    (guardado,) = archivos_subidos(app)
    with open(os.path.join(app.config["CARPETA_SUBIDAS"], guardado), "rb") as archivo:
        assert archivo.read() == JPEG_REAL


# === F. #13 (reusar la clave del admin en otros servicios) =========================
# No tiene prueba: no es un error del código de la tienda sino una práctica de quien
# administra (no repetir la clave del admin en otros servicios). Ver RESPUESTA_FARADAY.md.
