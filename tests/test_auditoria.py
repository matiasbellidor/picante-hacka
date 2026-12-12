"""Pruebas de los arreglos de la auditoría (una por falla encontrada).

Cada prueba reproduce el ataque que encontró la auditoría y comprueba que ya no funciona,
más un "control" que comprueba que el uso normal sigue andando.
"""

import json
from pathlib import Path

from conftest import (
    CLAVE,
    DIRECCION_A,
    agregar,
    aplicar_cupon,
    checkout,
    comprar,
    comprar_y_pagar,
    consultar,
    ejecutar,
    estado_pedido,
    login,
    logueado,
    pagar_simulado,
    post,
    productos_con_stock,
    registrar,
    token,
)

RAIZ = Path(__file__).resolve().parent.parent


def nueva_app(monkeypatch, **entorno):
    """Otra tienda sobre la misma base, con variables de entorno distintas."""
    for nombre, valor in entorno.items():
        if valor is None:
            monkeypatch.delenv(nombre, raising=False)
        else:
            monkeypatch.setenv(nombre, valor)
    from tienda import create_app

    aplicacion = create_app()
    aplicacion.testing = True
    return aplicacion


def cliente_desde(app, ip):
    cliente = app.test_client()
    cliente.environ_base["REMOTE_ADDR"] = ip
    return cliente


def stock(app, producto_id):
    return consultar(app, "SELECT stock FROM productos WHERE id = ?", (producto_id,))[0]["stock"]


def vencer(app, pedido_id, minutos=16):
    ejecutar(app, "UPDATE pedidos SET creado = datetime('now', ?) WHERE id = ?", (f"-{minutos} minutes", pedido_id))


# === 1. Logout invalida la cookie ===================================================

def test_logout_anula_la_cookie_copiada(app, cliente_a):
    copia = app.test_client()
    copia.set_cookie("session", cliente_a.get_cookie("session").value)
    assert logueado(copia), "la copia de la cookie debería andar antes del logout"

    post(cliente_a, "/logout")
    assert not logueado(cliente_a)
    # Ataque: el que robó la cookie la sigue usando después del logout.
    assert not logueado(copia)

    # Control: volver a entrar funciona.
    nuevo = app.test_client()
    login(nuevo, "a@prueba.test")
    assert logueado(nuevo)


# === 2. ProxyFix solo con PROXIES ====================================================

def _login_con_xff(cliente, xff, clave):
    datos = {"email": "a@prueba.test", "clave": clave, "csrf": token(cliente)}
    return cliente.post("/login", data=datos, headers={"X-Forwarded-For": xff})


def test_ip_real_detras_del_proxy_solo_con_proxies(app, monkeypatch, cliente_a):
    from tienda import seguridad

    # Sin PROXIES: X-Forwarded-For se ignora (cualquiera lo inventa para esquivar el límite).
    anon = app.test_client()
    codigos = [_login_con_xff(anon, f"9.9.9.{i}", "mala").status_code for i in range(6)]
    assert codigos[-1] == 429

    # Con PROXIES=1: cada IP real (la que pone el proxy) tiene su propio límite.
    seguridad._intentos.clear()
    detras = nueva_app(monkeypatch, PROXIES="1").test_client()
    for _ in range(5):
        _login_con_xff(detras, "5.5.5.5", "mala")
    assert _login_con_xff(detras, "5.5.5.5", "mala").status_code == 429
    assert _login_con_xff(detras, "7.7.7.7", CLAVE).status_code == 302
    # Y el https que avisa el proxy cuenta como https.
    seguro = detras.get("/", headers={"X-Forwarded-For": "7.7.7.7", "X-Forwarded-Proto": "https"})
    assert "Strict-Transport-Security" in seguro.headers


# === 3. Un extraño no bloquea la cuenta de otro ======================================

def test_fallos_de_un_atacante_no_bloquean_al_duenio(app, cliente_a):
    atacante = cliente_desde(app, "10.0.0.66")
    for _ in range(5):
        assert login(atacante, "a@prueba.test", "clave-equivocada").status_code == 200
    assert login(atacante, "a@prueba.test", "clave-equivocada").status_code == 429

    # El dueño, desde su IP, entra igual.
    duenio = cliente_desde(app, "10.0.0.7")
    login(duenio, "a@prueba.test", CLAVE)
    assert logueado(duenio)


def test_ataque_repartido_en_muchas_ips_se_frena(app, monkeypatch, cliente_a):
    from tienda import auth

    monkeypatch.setattr(auth, "LOGIN_CUENTA", 8)  # 50 en producción; menos para que la prueba sea rápida
    for i in range(8):
        login(cliente_desde(app, f"10.1.0.{i}"), "a@prueba.test", "clave-equivocada")
    otra_ip = cliente_desde(app, "10.1.1.1")
    assert login(otra_ip, "a@prueba.test", CLAVE).status_code == 429
    assert not logueado(otra_ip)


# === 4. Límite de registros por IP ===================================================

def test_registro_limitado_por_ip(app):
    cliente = cliente_desde(app, "10.2.0.1")
    codigos = [registrar(cliente, f"masivo{i}@prueba.test").status_code
               for i in range(12)]
    assert codigos[-1] == 429 and codigos[:10].count(429) == 0
    assert len(consultar(app, "SELECT id FROM usuarios WHERE email LIKE 'masivo%'")) <= 10

    # Control: otra IP se puede registrar.
    otra = cliente_desde(app, "10.2.0.2")
    registrar(otra, "normal@prueba.test")
    assert logueado(otra)


# === 5 y 6. Dockerfile y pasarela simulada ===========================================

def test_dockerfile_cookie_segura_y_sin_pago_simulado():
    activas = [linea for linea in (RAIZ / "Dockerfile").read_text().splitlines()
               if not linea.strip().startswith("#")]
    texto = "\n".join(activas)
    assert "COOKIE_SEGURA=1" in texto
    assert "PAGO_SIMULADO=1" not in texto


def test_pago_simulado_apagado_por_defecto(app, monkeypatch, cliente_a):
    pedido_id = comprar(cliente_a, app)
    apagada = nueva_app(monkeypatch, PAGO_SIMULADO=None)
    assert apagada.config["PAGO_SIMULADO"] is False

    cliente = apagada.test_client()
    login(cliente, "a@prueba.test")
    assert "pendiente de integrar" in cliente.get(f"/pedidos/{pedido_id}/pagar").get_data(as_text=True)
    assert post(cliente, f"/pedidos/{pedido_id}/pagar-simulado").status_code == 404
    assert estado_pedido(app, pedido_id) == "pendiente"


# === 7. Pedidos sin pagar no retienen stock para siempre ============================

def test_pedido_vencido_se_cancela_y_devuelve_stock_y_cupon(app, cliente_a, anon):
    producto = productos_con_stock(app)[0]["id"]
    inicial = stock(app, producto)
    agregar(cliente_a, producto, 2)
    aplicar_cupon(cliente_a, "BIENVENIDA10")
    pedido_id = checkout(cliente_a)
    assert stock(app, producto) == inicial - 2

    # A los 10 minutos sigue pendiente.
    vencer(app, pedido_id, minutos=10)
    cliente_a.get("/pedidos/")
    assert estado_pedido(app, pedido_id) == "pendiente"

    # A los 16 minutos se cancela solo: vuelve el stock y el cupón se puede usar de nuevo.
    vencer(app, pedido_id, minutos=16)
    cliente_a.get("/pedidos/")
    assert estado_pedido(app, pedido_id) == "cancelada"
    assert stock(app, producto) == inicial
    assert consultar(app, "SELECT * FROM cupon_usos WHERE pedido_id = ?", (pedido_id,)) == []

    # Un pedido cancelado no se puede pagar (ni por el webhook ni simulado).
    total = consultar(app, "SELECT total FROM pedidos WHERE id = ?", (pedido_id,))[0]["total"]
    from tienda.pedidos import firmar

    cuerpo = json.dumps({"pedido_id": pedido_id, "monto": total, "estado": "aprobado"}).encode()
    with app.app_context():
        firma = firmar(cuerpo)
    assert anon.post("/pedidos/webhook-pago", data=cuerpo, headers={"X-Firma": firma}).status_code == 400
    pagar_simulado(cliente_a, pedido_id)
    assert estado_pedido(app, pedido_id) == "cancelada"
    # El stock no se devuelve dos veces.
    cliente_a.get("/pedidos/")
    assert stock(app, producto) == inicial


def test_un_solo_pedido_pendiente_por_cliente(app, cliente_a):
    primero = comprar(cliente_a, app)
    agregar(cliente_a, productos_con_stock(app)[1]["id"], 1)
    # El segundo checkout lleva a pagar el primero, no crea otro.
    assert checkout(cliente_a) == primero
    pendientes = consultar(app, "SELECT id FROM pedidos WHERE estado = 'pendiente'")
    assert pendientes == [{"id": primero}]

    # Pagado el primero, ya puede comprar de nuevo.
    pagar_simulado(cliente_a, primero)
    segundo = checkout(cliente_a)
    assert segundo is not None and segundo != primero


def test_cancelar_solo_el_pedido_propio(app, cliente_a, cliente_b):
    producto = productos_con_stock(app)[0]["id"]
    inicial = stock(app, producto)
    agregar(cliente_a, producto, 1)
    pedido_a = checkout(cliente_a)

    assert post(cliente_b, f"/pedidos/{pedido_a}/cancelar").status_code == 404
    assert estado_pedido(app, pedido_a) == "pendiente"

    post(cliente_a, f"/pedidos/{pedido_a}/cancelar")
    assert estado_pedido(app, pedido_a) == "cancelada"
    assert stock(app, producto) == inicial

    # Un pedido pagado no se cancela.
    agregar(cliente_a, producto, 1)
    pagado = checkout(cliente_a)
    pagar_simulado(cliente_a, pagado)
    post(cliente_a, f"/pedidos/{pagado}/cancelar")
    assert estado_pedido(app, pagado) == "pagada"


# === 8. Checkout sin dirección ======================================================

def test_checkout_sin_direccion_va_al_perfil(app):
    cliente = app.test_client()
    registrar(cliente, "sindireccion@prueba.test")
    agregar(cliente, productos_con_stock(app)[0]["id"], 1)
    respuesta = post(cliente, "/pedidos/checkout")
    assert respuesta.status_code == 302 and "/perfil/" in respuesta.headers["Location"]
    assert consultar(app, "SELECT id FROM pedidos") == []


# === 9. Ids gigantes =================================================================

def test_ids_gigantes_dan_404(app, cliente_a, admin, anon):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    gigante = "9" * 30
    for cliente, ruta in [(anon, f"/productos/{gigante}"), (cliente_a, f"/pedidos/{gigante}"),
                          (cliente_a, f"/pedidos/{gigante}/pagar"), (admin, f"/admin/productos/{gigante}/editar")]:
        assert cliente.get(ruta).status_code == 404, ruta
    assert post(cliente_a, f"/resenas/{gigante}", {"texto": "hola"}).status_code == 404
    assert post(cliente_a, "/carrito/agregar", {"producto_id": gigante, "cantidad": 1}).status_code in (302, 404)


# === 10. Caracteres de control e invertidos ==========================================

MALOS = ["‮", "\x00", "\x07", "⁦", "​", "\x1b[31m"]


def test_caracteres_de_control_se_rechazan(app, cliente_a, admin):
    from tienda.seguridad import texto_limpio

    for malo in MALOS:
        assert texto_limpio(f"hola{malo}mundo") is None, repr(malo)
        post(cliente_a, "/perfil/", {"nombre": f"A{malo}", "direccion": DIRECCION_A})
        post(cliente_a, "/perfil/", {"nombre": "A", "direccion": f"Calle {malo}1"})
    usuario = consultar(app, "SELECT nombre, direccion FROM usuarios WHERE email = 'a@prueba.test'")[0]
    assert usuario["direccion"] == DIRECCION_A and not any(m in usuario["nombre"] for m in MALOS)

    producto = productos_con_stock(app)[0]["id"]
    comprar_y_pagar(cliente_a, app, producto)  # así el rechazo es por el texto, no por no haber comprado
    for malo in MALOS:
        post(cliente_a, f"/resenas/{producto}", {"texto": f"reseña{malo}falsa"})
        post(admin, "/admin/productos/nuevo",
             {"nombre": f"Prod{malo}", "descripcion": "d", "precio": "10", "stock": "1"})
    assert consultar(app, "SELECT id FROM resenas") == []
    assert consultar(app, "SELECT id FROM productos WHERE nombre LIKE 'Prod%'") == []

    nuevo = app.test_client()
    registrar(nuevo, "control@prueba.test", nombre="Mal‮vado")
    assert consultar(app, "SELECT id FROM usuarios WHERE email = 'control@prueba.test'") == []

    # Control: acentos, eñes, emojis y saltos de línea sí se aceptan.
    texto = "¡Muy rico! Ñandú 🧉👨‍👩‍👧\r\nLo recomiendo."
    post(cliente_a, f"/resenas/{producto}", {"texto": texto})
    assert consultar(app, "SELECT texto FROM resenas")[0]["texto"] == texto.replace("\r\n", "\n")


# === 11. 405 en español ==============================================================

def test_metodo_no_permitido_es_generico(anon):
    for metodo, ruta in [("TRACE", "/"), ("PUT", "/login"), ("DELETE", "/carrito/"), ("GET", "/logout")]:
        respuesta = anon.open(ruta, method=metodo)
        assert respuesta.status_code == 405, (metodo, ruta)
        html = respuesta.get_data(as_text=True)
        assert "No permitido" in html and "Method Not Allowed" not in html, (metodo, ruta)
        assert respuesta.headers.get("Allow"), (metodo, ruta)
        assert "default-src" in respuesta.headers.get("Content-Security-Policy", "")


# === 12. HSTS en producción ==========================================================

def test_hsts_con_cookie_segura(app, monkeypatch):
    assert "Strict-Transport-Security" not in app.test_client().get("/").headers
    produccion = nueva_app(monkeypatch, COOKIE_SEGURA="1")
    assert "max-age=" in produccion.test_client().get("/").headers.get("Strict-Transport-Security", "")


# === 13. Registro de ataques: sin falsos IDOR y con los 500 anotados =================

def _lineas(ruta):
    return [json.loads(linea) for linea in ruta.read_text().splitlines()] if ruta.exists() else []


def _tipos(linea):
    return {e["tipo"] for e in linea["etiquetas"]}


def test_registro_sin_falso_idor_en_productos_y_con_errores_500(app, monkeypatch, cliente_a, tmp_path):
    archivo = tmp_path / "registro.jsonl"
    app.extensions["registro"]["archivo"] = str(archivo)

    navegador = app.test_client()
    for producto in productos_con_stock(app)[:8]:
        navegador.get(f"/productos/{producto['id']}")
    assert not any("idor" in _tipos(linea) for linea in _lineas(archivo))

    # Control: recorrer pedidos ajenos sí se marca como IDOR.
    for pedido_id in range(100, 108):
        cliente_a.get(f"/pedidos/{pedido_id}")
    assert any("idor" in _tipos(linea) for linea in _lineas(archivo))

    # Un 500 queda anotado (en otra tienda: las rutas se agregan antes del primer pedido).
    archivo_500 = tmp_path / "registro-500.jsonl"
    otra = nueva_app(monkeypatch, REGISTRO_ARCHIVO=str(archivo_500))
    otra.config["PROPAGATE_EXCEPTIONS"] = False

    @otra.route("/_prueba_500")
    def explota():
        raise RuntimeError("explota")

    otra.test_client().get("/_prueba_500")
    ultima = _lineas(archivo_500)[-1]
    assert ultima["status"] == 500 and ultima["ruta"] == "/_prueba_500"
    assert "error_servidor" in _tipos(ultima)


# === 13. El límite de intentos no llena la memoria ==================================

def test_emails_gigantes_no_llenan_la_memoria_del_limite(app, anon):
    """Cada login con un email distinto y gigante quedaba guardado para siempre en el
    contador de intentos (incluso los que ya daban 429): con unos cientos de pedidos
    el servidor se queda sin memoria y se cae la tienda."""
    from tienda import seguridad

    csrf = token(anon)
    for i in range(40):
        email = f"{i}" + "a" * 100_000 + "@x.com"
        respuesta = anon.post("/login", data={"csrf": csrf, "email": email, "clave": "x"})
        assert respuesta.status_code in (200, 429)
    # Las claves guardan como mucho el largo máximo de un email, no 100 KB cada una.
    assert max(len(clave) for clave in seguridad._intentos) < 400
    # Los pedidos rechazados con 429 no agregan claves nuevas.
    assert len(seguridad._intentos) <= 1 + 2 * 20


def test_las_claves_viejas_del_limite_se_borran(app, monkeypatch):
    from tienda import seguridad

    ahora = [1_000_000.0]
    monkeypatch.setattr(seguridad.time, "time", lambda: ahora[0])
    seguridad._ultima_limpieza[0] = 0.0
    for i in range(50):
        seguridad.anotar_fallo(f"cuenta:{i}@x.com")
    assert len(seguridad._intentos) == 50
    # Pasada la ventana más larga, el próximo fallo borra las claves viejas.
    ahora[0] += seguridad.VENTANA_MAXIMA + 61
    seguridad.anotar_fallo("cuenta:nueva@x.com")
    assert list(seguridad._intentos) == ["cuenta:nueva@x.com"]


def test_registro_rechaza_emails_de_mas_de_254(app):
    cliente = app.test_client()
    largo = "a" * 64 + "@" + "b" * 190 + "." + "c" * 50
    registrar(cliente, largo)
    assert consultar(app, "SELECT id FROM usuarios WHERE email = ?", (largo,)) == []
    # Control: un email normal se sigue registrando y entra.
    registrar(cliente, "normal@prueba.test")
    assert logueado(cliente)


# === 14. Las reglas de comportamiento del registro no llenan la memoria ============

def test_comportamiento_borra_ips_y_rutas_viejas(monkeypatch):
    """Un escáner pide miles de rutas distintas con número (/x1/1, /x2/1...) y desde
    muchas IPs: cada una quedaba guardada para siempre en las reglas de comportamiento
    y la memoria del servidor subía sin parar."""
    from tienda import reglas_vigia

    ahora = [1_000_000.0]
    monkeypatch.setattr(reglas_vigia.time, "time", lambda: ahora[0])
    c = reglas_vigia.Comportamiento()
    for i in range(500):
        c.analizar(f"10.0.{i // 250}.{i % 250}", "POST", f"/r{i}/1/" + "b" * 3000, 401)
    assert len(c.ids_vistos) == 500 and len(c.peticiones) == 500
    # Las rutas se guardan recortadas, no de 3 KB cada una.
    assert max(len(base) for _ip, base in c.ids_vistos) <= c.MAX_RUTA_BASE
    # Pasado un rato sin actividad, la próxima petición borra todo lo viejo.
    ahora[0] += 120
    c.analizar("10.9.9.9", "GET", "/", 200)
    assert list(c.peticiones) == ["10.9.9.9"]
    assert not c.ids_vistos and not c.logins_fallidos and not c.avisado


def test_comportamiento_sigue_detectando_despues_de_limpiar(monkeypatch):
    from tienda import reglas_vigia

    ahora = [1_000_000.0]
    monkeypatch.setattr(reglas_vigia.time, "time", lambda: ahora[0])
    c = reglas_vigia.Comportamiento()
    c.analizar("1.1.1.1", "GET", "/", 200)
    ahora[0] += 120  # fuerza una limpieza en el próximo pedido
    tipos = []
    for i in range(1, 7):
        tipos += [h["tipo"] for h in c.analizar("2.2.2.2", "GET", f"/pedidos/{i}", 200)]
        tipos += [h["tipo"] for h in c.analizar("2.2.2.2", "POST", "/login", 401)]
        ahora[0] += 1
    assert "idor" in tipos and "fuerza_bruta" in tipos
