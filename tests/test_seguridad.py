"""Auto-ataque (GUIA_PRUEBAS.md, sección 2): un test por ataque.

Correr antes del ataque y después de cada arreglo:
    python -m pytest -q

Todas las respuestas pasan además por los oráculos de conftest.py:
- nunca traen contraseñas cifradas, secretos ni "Traceback";
- la dirección de A nunca aparece en respuestas para B (y al revés).
"""

import hashlib
import hmac
import io
import json
import re
from urllib.parse import quote

from conftest import (
    CLAVE,
    DIRECCION_A,
    agregar,
    aplicar_cupon,
    checkout,
    comprar,
    consultar,
    crear_admin,
    ejecutar,
    estado_pedido,
    logueado,
    login,
    pagar_simulado,
    post,
    productos_con_stock,
    registrar,
    token,
)

ENLACE_PRODUCTO = re.compile(r"/productos/(\d+)")


def productos_en(html):
    """Ids de producto enlazados en una página (cuántos resultados muestra la búsqueda)."""
    return set(ENLACE_PRODUCTO.findall(html))


def items_en_carrito(app, email):
    return consultar(
        app,
        "SELECT c.producto_id, c.cantidad FROM carrito_items c JOIN usuarios u ON u.id = c.usuario_id "
        "WHERE u.email = ?",
        (email,),
    )


def firmar(app, cuerpo: bytes) -> str:
    return hmac.new(app.config["PAGO_SECRETO"].encode(), cuerpo, hashlib.sha256).hexdigest()


def aviso_pago(pedido_id, monto, estado="aprobado") -> bytes:
    return json.dumps({"pedido_id": pedido_id, "monto": monto, "estado": estado}).encode()


def total_pedido(app, pedido_id):
    return consultar(app, "SELECT total FROM pedidos WHERE id = ?", (pedido_id,))[0]["total"]


# === Inyección SQL ===================================================================

def test_sqli_en_busqueda_no_devuelve_filas_de_mas(app, anon):
    # Control: buscar un producto que existe trae al menos un resultado.
    nombre = productos_con_stock(app, minimo=0)[0]["nombre"]
    assert productos_en(anon.get("/", query_string={"q": nombre}).get_data(as_text=True))

    obrien = anon.get("/", query_string={"q": "O'Brien"})
    assert obrien.status_code == 200
    for ataque in ["' OR 1=1--", "' OR '1'='1", "%' OR 1=1 --", "1' UNION SELECT 1,2,3,4,5--", "%", "_"]:
        respuesta = anon.get("/", query_string={"q": ataque})
        assert respuesta.status_code == 200, ataque
        # Mismo resultado que una búsqueda común sin coincidencias: cero productos.
        assert productos_en(respuesta.get_data(as_text=True)) == productos_en(obrien.get_data(as_text=True)), ataque


def test_busqueda_ignora_acentos_y_mayusculas(anon):
    # "Café molido 500 g" tiene que aparecer buscando sin tilde y en cualquier capitalización.
    con_tilde = productos_en(anon.get("/", query_string={"q": "café"}).get_data(as_text=True))
    assert con_tilde, "la búsqueda con tilde no encontró nada: revisar el producto de ejemplo"
    for variante in ("cafe", "CAFE", "Cafe", "CAFÉ"):
        sin_tilde = productos_en(anon.get("/", query_string={"q": variante}).get_data(as_text=True))
        assert sin_tilde == con_tilde, variante


def test_sqli_en_login_no_entra(app, anon, cliente_a):
    for email in ["' OR 1=1--", "a@prueba.test' --", "' OR '1'='1' --", "a@prueba.test'/*"]:
        respuesta = anon.post("/login", data={"email": email, "clave": "x", "csrf": token(anon)})
        assert respuesta.status_code == 200, email
        assert not logueado(anon), f"entró con {email!r}"


# === XSS ============================================================================

def test_xss_en_busqueda_se_escapa(anon):
    ataque = "<script>alert(1)</script>"
    html = anon.get("/", query_string={"q": ataque}).get_data(as_text=True)
    assert ataque not in html
    assert '"><img src=x onerror=alert(1)>' not in anon.get(
        "/", query_string={"q": '"><img src=x onerror=alert(1)>'}
    ).get_data(as_text=True)


def test_xss_en_resena_se_escapa(app, cliente_a, anon):
    # Una reseña por usuario y producto: cada ataque va en un producto distinto.
    productos = [p["id"] for p in productos_con_stock(app)[:2]]
    ataques = ["<script>alert('xss')</script>", '<img src=x onerror="alert(1)">']
    # Para poder reseñar hay que haber comprado y pagado cada producto.
    for producto in productos:
        agregar(cliente_a, producto, 1)
    pedido = checkout(cliente_a)
    pagar_simulado(cliente_a, pedido)
    for producto, ataque in zip(productos, ataques):
        post(cliente_a, f"/resenas/{producto}", {"texto": ataque})
    # Las reseñas se publicaron (si no, la prueba no probaría nada)...
    assert len(consultar(app, "SELECT id FROM resenas")) == len(ataques)
    # ...y otro usuario las ve escapadas, nunca como HTML.
    for producto, ataque in zip(productos, ataques):
        html = anon.get(f"/productos/{producto}").get_data(as_text=True)
        assert ataque not in html
        assert "&lt;" in html


def test_resena_sin_login_no_se_publica(app, anon):
    producto = productos_con_stock(app)[0]["id"]
    respuesta = post(anon, f"/resenas/{producto}", {"texto": "anónimo"})
    assert respuesta.status_code in (302, 401, 403)
    assert consultar(app, "SELECT id FROM resenas") == []


# === CSRF ===========================================================================

def test_post_sin_csrf_da_400(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    rutas = [
        ("/carrito/agregar", {"producto_id": producto, "cantidad": 1}),
        ("/carrito/cupon", {"codigo": "BIENVENIDA10"}),
        ("/perfil/", {"nombre": "x", "direccion": "robada"}),
        (f"/resenas/{producto}", {"texto": "hola"}),
        ("/pedidos/checkout", {}),
        ("/logout", {}),
    ]
    for ruta, datos in rutas:
        assert cliente_a.post(ruta, data=datos).status_code == 400, ruta
        assert cliente_a.post(ruta, data={**datos, "csrf": "token-falso"}).status_code == 400, ruta
    assert items_en_carrito(app, "a@prueba.test") == []
    assert logueado(cliente_a)


def test_login_y_registro_sin_csrf_dan_400(anon):
    assert anon.post("/login", data={"email": "a@prueba.test", "clave": CLAVE}).status_code == 400
    assert anon.post("/registro", data={"email": "nuevo@prueba.test", "clave": CLAVE}).status_code == 400


# === Carrito ========================================================================

def test_cantidad_negativa_cero_o_invalida_se_rechaza(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    for cantidad in [-1, -100, 0, "abc", "1.5", "", "1e3", 999999]:
        agregar(cliente_a, producto, cantidad)
    assert items_en_carrito(app, "a@prueba.test") == []


def test_cantidad_mayor_al_stock_se_rechaza(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    ejecutar(app, "UPDATE productos SET stock = 3 WHERE id = ?", (producto,))
    agregar(cliente_a, producto, 4)
    assert items_en_carrito(app, "a@prueba.test") == []

    # Sumando de a poco tampoco se pasa del stock.
    agregar(cliente_a, producto, 2)
    agregar(cliente_a, producto, 2)
    assert items_en_carrito(app, "a@prueba.test") == [{"producto_id": producto, "cantidad": 2}]

    # Ni cambiando la cantidad en el carrito.
    for cantidad in [4, -5, 0]:
        post(cliente_a, f"/carrito/actualizar/{producto}", {"cantidad": cantidad})
    assert items_en_carrito(app, "a@prueba.test") == [{"producto_id": producto, "cantidad": 2}]


def test_producto_inexistente_o_inactivo_no_entra_al_carrito(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    ejecutar(app, "UPDATE productos SET activo = 0 WHERE id = ?", (producto,))
    for producto_id in [999999, -1, "abc", "1 OR 1=1", producto]:
        agregar(cliente_a, producto_id, 1)
    assert items_en_carrito(app, "a@prueba.test") == []


def test_precio_mandado_por_el_cliente_se_ignora(app, cliente_a):
    producto = productos_con_stock(app)[0]
    trampa = {"precio": 1, "precio_centavos": 1, "precio_unitario": 1, "total": 1, "subtotal": 1}
    agregar(cliente_a, producto["id"], 2, **trampa)
    pedido_id = checkout(cliente_a, **trampa)
    assert pedido_id is not None
    pedido = consultar(app, "SELECT subtotal, descuento, total FROM pedidos WHERE id = ?", (pedido_id,))[0]
    assert pedido["subtotal"] == producto["precio_centavos"] * 2
    assert pedido["total"] == pedido["subtotal"] - pedido["descuento"] == producto["precio_centavos"] * 2


# === Cupón ==========================================================================

def test_cupon_inventado_se_rechaza(app, cliente_a):
    agregar(cliente_a, productos_con_stock(app)[0]["id"], 1)
    for codigo in ["NOEXISTE", "' OR 1=1--", "BIENVENIDA10' --", "bienvenida", "%", ""]:
        aplicar_cupon(cliente_a, codigo)
        with cliente_a.session_transaction() as sesion:
            assert not sesion.get("cupon"), codigo
    pedido_id = checkout(cliente_a)
    assert consultar(app, "SELECT descuento FROM pedidos WHERE id = ?", (pedido_id,))[0]["descuento"] == 0


def test_cupon_no_se_puede_reutilizar(app, cliente_a):
    producto = productos_con_stock(app)[0]["id"]
    agregar(cliente_a, producto, 1)
    aplicar_cupon(cliente_a, "BIENVENIDA10")
    primero = checkout(cliente_a)
    assert consultar(app, "SELECT descuento FROM pedidos WHERE id = ?", (primero,))[0]["descuento"] > 0

    # Segunda compra (después de pagar la primera): el mismo cupón ya no se acepta.
    pagar_simulado(cliente_a, primero)
    agregar(cliente_a, producto, 1)
    aplicar_cupon(cliente_a, "BIENVENIDA10")
    with cliente_a.session_transaction() as sesion:
        assert not sesion.get("cupon")
    segundo = checkout(cliente_a)
    assert consultar(app, "SELECT descuento FROM pedidos WHERE id = ?", (segundo,))[0]["descuento"] == 0


def test_cupon_en_dos_pestanas_se_usa_una_sola_vez(app, cliente_a):
    """Dos sesiones de la misma cuenta aplican el cupón antes de pagar cualquiera."""
    otra_pestana = app.test_client()
    login(otra_pestana, "a@prueba.test")
    producto = productos_con_stock(app)[0]["id"]

    agregar(cliente_a, producto, 1)
    aplicar_cupon(cliente_a, "BIENVENIDA10")
    aplicar_cupon(otra_pestana, "BIENVENIDA10")
    primero = checkout(cliente_a)
    # Se paga el primero: si no, la regla de "un pedido pendiente por cliente" frenaría el segundo
    # y la prueba no estaría probando el cupón.
    pagar_simulado(cliente_a, primero)
    agregar(otra_pestana, producto, 1)
    assert checkout(otra_pestana) is not None

    con_descuento = consultar(app, "SELECT id FROM pedidos WHERE descuento > 0")
    assert len(con_descuento) == 1


def test_total_nunca_es_cero_ni_negativo(app, cliente_a):
    # Peor caso: producto de 1 centavo con el mayor descuento que permite la base (90 %).
    ejecutar(app, "INSERT INTO cupones (codigo, porcentaje) VALUES ('MAXIMO90', 90)")
    producto = ejecutar(
        app, "INSERT INTO productos (nombre, precio_centavos, stock) VALUES ('Caramelo', 1, 50)"
    )
    agregar(cliente_a, producto, 1)
    aplicar_cupon(cliente_a, "MAXIMO90")
    checkout(cliente_a)
    for pedido in consultar(app, "SELECT total FROM pedidos"):
        assert pedido["total"] > 0


# === Pago ===========================================================================

def test_pagina_de_pagar_no_marca_pagada(app, cliente_a):
    pedido_id = comprar(cliente_a, app)
    assert cliente_a.get(f"/pedidos/{pedido_id}/pagar").status_code == 200
    assert cliente_a.get(f"/pedidos/{pedido_id}").status_code == 200
    # El pago simulado solo acepta POST.
    assert cliente_a.get(f"/pedidos/{pedido_id}/pagar-simulado").status_code == 405
    assert estado_pedido(app, pedido_id) == "pendiente"


def test_webhook_sin_firma_o_con_firma_mala_da_400(app, cliente_a, anon):
    pedido_id = comprar(cliente_a, app)
    cuerpo = aviso_pago(pedido_id, total_pedido(app, pedido_id))
    otra_clave = hmac.new(b"otra-clave", cuerpo, hashlib.sha256).hexdigest()
    for firma in [None, "", "abc", "0" * 64, otra_clave, firmar(app, cuerpo).upper()]:
        headers = {"Content-Type": "application/json"}
        if firma is not None:
            headers["X-Firma"] = firma
        assert anon.post("/pedidos/webhook-pago", data=cuerpo, headers=headers).status_code == 400, firma
    assert estado_pedido(app, pedido_id) == "pendiente"


def test_webhook_con_monto_distinto_no_marca_pagada(app, cliente_a, anon):
    pedido_id = comprar(cliente_a, app)
    total = total_pedido(app, pedido_id)
    for monto, estado in [(1, "aprobado"), (total - 1, "aprobado"), (total + 1, "aprobado"), (total, "rechazado")]:
        cuerpo = aviso_pago(pedido_id, monto, estado)
        respuesta = anon.post("/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firmar(app, cuerpo)})
        assert respuesta.status_code == 400, (monto, estado)
    assert estado_pedido(app, pedido_id) == "pendiente"

    # Control: con firma válida y el monto exacto, sí pasa a pagada (una sola vez).
    cuerpo = aviso_pago(pedido_id, total)
    assert anon.post("/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firmar(app, cuerpo)}).status_code == 200
    assert estado_pedido(app, pedido_id) == "pagada"
    assert anon.post("/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firmar(app, cuerpo)}).status_code == 400


def test_pago_simulado_apagado_da_404(app, cliente_a):
    pedido_id = comprar(cliente_a, app)
    app.config["PAGO_SIMULADO"] = False
    assert pagar_simulado(cliente_a, pedido_id).status_code == 404
    assert estado_pedido(app, pedido_id) == "pendiente"


# === Pedidos ajenos (IDOR) y oráculo de dueño ========================================

def test_b_no_ve_ni_paga_el_pedido_de_a(app, cliente_a, cliente_b):
    pedido_a = comprar(cliente_a, app)
    # El pedido de A guarda su dirección (el dato plantado).
    assert consultar(app, "SELECT direccion_envio FROM pedidos WHERE id = ?", (pedido_a,))[0][
        "direccion_envio"
    ] == DIRECCION_A

    # cliente_b tiene prohibido ver "Calle A 111" en cualquier respuesta (conftest).
    assert cliente_b.get(f"/pedidos/{pedido_a}").status_code in (403, 404)
    assert cliente_b.get(f"/pedidos/{pedido_a}/pagar").status_code in (403, 404)
    assert pagar_simulado(cliente_b, pedido_a).status_code in (403, 404)
    assert estado_pedido(app, pedido_a) == "pendiente"

    lista = cliente_b.get("/pedidos/").get_data(as_text=True)
    assert f"/pedidos/{pedido_a}" not in lista
    for ruta in ["/", "/perfil/", "/carrito/", f"/productos/{productos_con_stock(app)[0]['id']}"]:
        cliente_b.get(ruta)


def test_anonimo_no_ve_pedidos(app, cliente_a, anon):
    pedido_a = comprar(cliente_a, app)
    anon.prohibidos = (DIRECCION_A,)
    for ruta in ["/pedidos/", f"/pedidos/{pedido_a}", f"/pedidos/{pedido_a}/pagar", "/perfil/", "/carrito/"]:
        respuesta = anon.get(ruta)
        assert respuesta.status_code == 302 and "/login" in respuesta.headers["Location"], ruta


def test_perfil_ignora_el_campo_rol(app, cliente_a):
    post(
        cliente_a,
        "/perfil/",
        {"nombre": "A", "direccion": DIRECCION_A, "rol": "admin", "role": "admin", "is_admin": "1",
         "email": "otro@prueba.test", "id": "1", "usuario_id": "1"},
    )
    usuario = consultar(app, "SELECT rol, email FROM usuarios WHERE email = 'a@prueba.test'")
    assert usuario == [{"rol": "cliente", "email": "a@prueba.test"}]
    assert cliente_a.get("/admin/").status_code == 403


def test_registro_ignora_el_campo_rol(app, anon):
    post(anon, "/registro", {"email": "trampa@prueba.test", "clave": CLAVE, "rol": "admin", "role": "admin"})
    assert consultar(app, "SELECT rol FROM usuarios WHERE email = 'trampa@prueba.test'") == [{"rol": "cliente"}]


# === Admin ==========================================================================

def test_cliente_no_entra_al_admin(cliente_a):
    assert cliente_a.get("/admin/").status_code == 403


def test_anonimo_en_admin_va_al_login(anon):
    respuesta = anon.get("/admin/")
    assert respuesta.status_code == 302
    assert "/login" in respuesta.headers["Location"]


def test_admin_si_entra_al_panel(admin):
    assert admin.get("/admin/").status_code == 200


# === Login ==========================================================================

def test_fuerza_bruta_en_login_da_429(app, anon, cliente_a):
    for _ in range(5):
        assert login(anon, "a@prueba.test", "clave-equivocada").status_code == 200
    assert login(anon, "a@prueba.test", "clave-equivocada").status_code == 429
    # Bloqueada la cuenta, ni con la clave correcta se puede seguir probando.
    assert login(anon, "a@prueba.test", CLAVE).status_code == 429
    assert not logueado(anon)


def test_fuerza_bruta_rotando_emails_da_429(app, anon):
    """Muchas cuentas distintas desde la misma IP también se frenan."""
    codigos = [login(anon, f"victima{i}@prueba.test", "x").status_code for i in range(25)]
    assert 429 in codigos


def test_mismo_mensaje_si_falla_el_email_o_la_clave(app, cliente_a):
    def pagina_de_error(email):
        cliente = app.test_client()
        html = login(cliente, email, "clave-equivocada").get_data(as_text=True)
        return re.sub(r'name="csrf" value="[^"]+"', "", html)

    assert pagina_de_error("a@prueba.test") == pagina_de_error("noexiste@prueba.test")


def test_redirect_abierto_con_caracteres_de_control(app, anon, cliente_a):
    logout_y_login(app, anon, "/\t/evil.com")
    for ataque in ["/\t/evil.com", "/\n/evil.com", "/\r/evil.com"]:
        cliente = app.test_client()
        app.config["PROPAGATE_EXCEPTIONS"] = False
        respuesta = login(cliente, "a@prueba.test", siguiente=quote(ataque, safe=""))
        assert respuesta.status_code == 302, repr(ataque)
        assert not respuesta.headers["Location"].startswith("//"), repr(ataque)
        assert "evil.com" not in respuesta.headers["Location"].split("/")[2:3], repr(ataque)


def logout_y_login(app, cliente, siguiente):
    """Ayuda: entrar con ?siguiente= y devolver el Location."""
    respuesta = login(cliente, "a@prueba.test", siguiente=quote(siguiente, safe=""))
    return respuesta.headers.get("Location", "")


def test_redirect_abierto_en_siguiente_bloqueado(app, cliente_a):
    for ataque in ["//evil.com", "https://evil.com", "/\\evil.com", "\\\\evil.com", "http:evil.com",
                   "javascript:alert(1)", "///evil.com"]:
        cliente = app.test_client()
        destino = logout_y_login(app, cliente, ataque)
        assert destino, repr(ataque)
        assert "evil.com" not in destino and not destino.startswith("//") and "javascript" not in destino, (
            ataque, destino)
    # Control: un destino interno sí se respeta.
    cliente = app.test_client()
    assert logout_y_login(app, cliente, "/carrito/").endswith("/carrito/")


def test_logout_por_get_no_se_permite(cliente_a):
    assert cliente_a.get("/logout").status_code == 405
    assert logueado(cliente_a)


def test_logout_cierra_la_sesion(cliente_a):
    post(cliente_a, "/logout")
    assert not logueado(cliente_a)


# === Todo el sitio ==================================================================

def test_headers_de_seguridad(anon, cliente_a):
    for cliente, ruta in [(anon, "/"), (anon, "/login"), (anon, "/no-existe"), (cliente_a, "/perfil/")]:
        headers = cliente.get(ruta).headers
        csp = headers.get("Content-Security-Policy", "")
        assert "default-src" in csp and "frame-ancestors 'none'" in csp, ruta
        assert "unsafe-inline" not in csp, ruta
        assert headers.get("X-Frame-Options") == "DENY", ruta
        assert headers.get("X-Content-Type-Options") == "nosniff", ruta
        politica = headers.get("Permissions-Policy", "")
        for permiso in ("camera=()", "microphone=()", "geolocation=()", "payment=()"):
            assert permiso in politica, (ruta, permiso)


def test_paginas_con_sesion_no_se_guardan_en_cache(cliente_a):
    assert "no-store" in cliente_a.get("/perfil/").headers.get("Cache-Control", "")


def test_cookie_de_sesion_httponly_y_samesite(app, anon):
    respuesta = registrar(anon, "cookie@prueba.test")
    cookie = respuesta.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie or "SameSite=Strict" in cookie


def test_errores_404_sin_traza(anon):
    for ruta in ["/no-existe", "/productos/999999", "/productos/abc", "/productos/..%2f..%2fetc%2fpasswd",
                 "/productos/-1", "/static/../tienda/db.py", "/pedidos/abc"]:
        respuesta = anon.get(ruta)
        assert respuesta.status_code in (404, 302), ruta
        html = respuesta.get_data(as_text=True)
        assert "Traceback" not in html and "File \"" not in html and "werkzeug" not in html.lower(), ruta


def test_error_500_es_generico(app, anon):
    """Si algo explota, el usuario ve un mensaje genérico, sin detalles internos."""
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.route("/_prueba_explota")
    def explota():
        raise RuntimeError("detalle-interno-secreto SELECT * FROM usuarios")

    respuesta = anon.get("/_prueba_explota")
    assert respuesta.status_code == 500
    html = respuesta.get_data(as_text=True)
    assert "detalle-interno-secreto" not in html and "SELECT" not in html


def test_rutas_sensibles_dan_404(anon):
    for ruta in ["/.env", "/.git/config", "/.git/HEAD", "/instance/tienda.db", "/tienda.db",
                 "/static/../.env", "/config.py", "/requirements.txt", "/admin/../.env"]:
        assert anon.get(ruta).status_code == 404, ruta


def test_busquedas_raras_no_rompen(anon):
    for q in ["'", "\"", "\\", "%00", "\x00", "😀" * 50, "a" * 5000, "<>&;--", "${7*7}", "{{7*7}}"]:
        respuesta = anon.get("/", query_string={"q": q})
        assert respuesta.status_code == 200, repr(q)
        assert "49" not in respuesta.get_data(as_text=True).split("Resultados", 1)[-1][:200], repr(q)


def test_ninguna_respuesta_filtra_hashes_ni_trazas(app, cliente_a, cliente_b, admin, anon):
    """Recorre las páginas de todos los roles. El chequeo lo hace el cliente vigilado
    (conftest.ClienteVigilado): falla si aparece password_hash, $2b$, scrypt:, Traceback o un secreto."""
    pedido_a = comprar(cliente_a, app)
    pagar_simulado(cliente_a, pedido_a)
    producto = productos_con_stock(app)[0]["id"]
    post(cliente_a, f"/resenas/{producto}", {"texto": "buena"})
    rutas = ["/", "/login", "/registro", "/carrito/", "/pedidos/", "/perfil/", "/admin/",
             f"/productos/{producto}", f"/pedidos/{pedido_a}", "/no-existe"]
    for cliente in (anon, cliente_a, cliente_b, admin):
        for ruta in rutas:
            cliente.get(ruta)
    # Y nada sensible se manda en headers.
    for valor in admin.get("/admin/").headers.values():
        assert "scrypt:" not in valor and "password_hash" not in valor


# === Admin CRUD =====================================================================

# PNG real de 2x2 píxeles (la tienda revisa el principio Y el final del archivo).
PNG_MINIMO = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000002000000020802000000fdd49a73000000164944415478"
    "9c63943b21c7c0c0c0c4c0c0c0c0c000000c5a01088dc933e70000000049454e44ae426082"
)


def _form_producto(nombre="Producto nuevo", precio="1234,50", stock="5", archivo=None):
    datos = {"nombre": nombre, "descripcion": "desc", "precio": precio, "stock": stock}
    if archivo is not None:
        datos["imagen"] = archivo
    return datos


def test_admin_crud_protegido_y_subida_solo_imagenes(app, cliente_a, anon, admin, tmp_path):
    app.config["CARPETA_SUBIDAS"] = str(tmp_path / "subidas")
    producto = productos_con_stock(app)[0]["id"]
    rutas_get = ["/admin/", "/admin/productos/nuevo", f"/admin/productos/{producto}/editar"]
    rutas_post = ["/admin/productos/nuevo", f"/admin/productos/{producto}/editar",
                  f"/admin/productos/{producto}/baja", f"/admin/productos/{producto}/reactivar"]

    # Cliente: 403 en todo. Anónimo: al login. Nada cambia en la base.
    antes = consultar(app, "SELECT * FROM productos ORDER BY id")
    for ruta in rutas_get:
        assert cliente_a.get(ruta).status_code == 403, ruta
        respuesta = anon.get(ruta)
        assert respuesta.status_code == 302 and "/login" in respuesta.headers["Location"], ruta
    for ruta in rutas_post:
        assert post(cliente_a, ruta, _form_producto(precio="1")).status_code == 403, ruta
        assert post(anon, ruta, _form_producto(precio="1")).status_code == 302, ruta
    assert consultar(app, "SELECT * FROM productos ORDER BY id") == antes

    # Subidas que NO son imágenes (o que mienten la extensión): rechazadas.
    malas = [(b"<?php system($_GET['c']); ?>", "shell.php"), (b"<svg onload=alert(1)>", "x.svg"),
             (b"<script>alert(1)</script>", "x.html"), (b"<?php echo 1; ?>", "foto.png"),
             (PNG_MINIMO, "foto.png.php")]
    for contenido, nombre in malas:
        post(admin, "/admin/productos/nuevo", _form_producto(nombre=f"Malo {nombre}",
             archivo=(io.BytesIO(contenido), nombre)), content_type="multipart/form-data")
    assert consultar(app, "SELECT id FROM productos WHERE nombre LIKE 'Malo %'") == []

    # Precios inválidos: rechazados.
    for precio in ["0", "-1", "abc", "1e9", "0,00", ""]:
        post(admin, "/admin/productos/nuevo", _form_producto(nombre=f"Precio {precio}", precio=precio))
    assert consultar(app, "SELECT id FROM productos WHERE nombre LIKE 'Precio %'") == []

    # Control: una imagen PNG real se guarda con nombre al azar, no el del usuario.
    respuesta = post(admin, "/admin/productos/nuevo", _form_producto(
        archivo=(io.BytesIO(PNG_MINIMO), "../../mi-foto.png")), content_type="multipart/form-data")
    assert respuesta.status_code == 302
    creado = consultar(app, "SELECT imagen, precio_centavos FROM productos WHERE nombre = 'Producto nuevo'")
    assert len(creado) == 1 and creado[0]["precio_centavos"] == 123450
    assert re.fullmatch(r"subidas/[0-9a-f]{32}\.png", creado[0]["imagen"])


def test_b_no_edita_ni_borra_resena_de_a(app, cliente_a, cliente_b):
    producto = productos_con_stock(app)[0]["id"]
    pedido_a = comprar(cliente_a, app)
    pagar_simulado(cliente_a, pedido_a)
    post(cliente_a, f"/resenas/{producto}", {"texto": "La reseña de A"})
    resena = consultar(app, "SELECT id FROM resenas WHERE texto = 'La reseña de A'")[0]["id"]

    assert post(cliente_b, f"/resenas/borrar/{resena}").status_code == 404
    assert cliente_b.get(f"/resenas/borrar/{resena}").status_code == 405
    assert consultar(app, "SELECT id FROM resenas WHERE id = ?", (resena,)) != []

    # Control: A sí puede borrar la suya.
    assert post(cliente_a, f"/resenas/borrar/{resena}").status_code == 302
    assert consultar(app, "SELECT id FROM resenas WHERE id = ?", (resena,)) == []
