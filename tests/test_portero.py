"""Pruebas del portero (portero/).

Lo más importante: un cliente normal NUNCA se desvía a la copia (falso positivo = perder un
cliente o un juez). Después: los ataques seguros sí se desvían, la IP marcada queda marcada,
la lista blanca nunca se desvía y, si la copia se cae, nadie termina en la real.

Las tiendas real y copia corren de verdad en puertos libres de 127.0.0.1 (servidor de
Werkzeug en un hilo); el portero se prueba con el cliente de pruebas de Werkzeug.
"""

import json
import re
import socket
import sqlite3
import threading

import pytest
from werkzeug.serving import make_server
from werkzeug.test import Client

from portero.datos_falsos import sembrar
from portero.portero import LIMITE_CUERPO, Portero
from portero.reglas import COPIA, REAL, decidir, etiquetar, leer_lista_blanca

TOKEN_CSRF = re.compile(r'name="csrf" value="([^"]+)"')


@pytest.fixture(autouse=True)
def modo_activo(monkeypatch):
    """Estas pruebas son del desvío de verdad: modo activo (el modo sombra está en test_portero_sombra.py)."""
    monkeypatch.setenv("PORTERO_MODO", "activo")
NAVEGADOR = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"

# Datos de un cliente normal, a propósito con cosas que "parecen" raras.
EMAIL = "maria.oconnor@correo.test"
CLAVE = "Clave'#segura2026"                                  # comilla + numeral
NOMBRE = "María José O'Connor"                               # apóstrofo
DIRECCION = "Av. 18 de Julio 1234, apto 5 'B' -- timbre roto"  # comillas + guiones
RESENA = "Excelente mate 'de verdad' -- 10/10 & lo recomiendo #1"


# --- Ayudas -------------------------------------------------------------------------

class Servidor:
    """Corre una app WSGI en un puerto libre de 127.0.0.1, en un hilo."""

    def __init__(self, app):
        self.servidor = make_server("127.0.0.1", 0, app, threaded=True)
        self.url = f"http://127.0.0.1:{self.servidor.server_port}"
        self.hilo = threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.hilo.start()

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


class Contador:
    """Envuelve una app y cuenta cuántas peticiones le llegan."""

    def __init__(self, app):
        self.app = app
        self.veces = 0

    def __call__(self, environ, start_response):
        self.veces += 1
        return self.app(environ, start_response)


def puerto_cerrado():
    """Un puerto donde no escucha nadie."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Visitante(Client):
    """Cliente de pruebas con IP y headers propios (environ_base) en cada petición."""

    def __init__(self, app, ip):
        super().__init__(app)
        self.environ_base = {"REMOTE_ADDR": ip, "HTTP_USER_AGENT": NAVEGADOR}

    def open(self, *args, **kwargs):
        kwargs["environ_base"] = {**self.environ_base, **kwargs.get("environ_base", {})}
        return super().open(*args, **kwargs)


def cliente_desde(portero, ip):
    return Visitante(portero, ip)


def decisiones(archivo, ip=None):
    with open(archivo, encoding="utf-8") as f:
        lineas = [json.loads(linea) for linea in f]
    return [d for d in lineas if ip is None or d["ip"] == ip]


def token(cliente, ruta="/login"):
    html = cliente.get(ruta).get_data(as_text=True)
    encontrado = TOKEN_CSRF.search(html)
    assert encontrado, f"no hay token CSRF en {ruta}"
    return encontrado.group(1)


def post(cliente, ruta, datos, pagina="/login", **kwargs):
    return cliente.post(ruta, data={**datos, "csrf": token(cliente, pagina)}, **kwargs)


def filas(db, sql, parametros=()):
    with sqlite3.connect(db) as conexion:
        return conexion.execute(sql, parametros).fetchall()


# --- Tiendas real y copia corriendo de verdad --------------------------------------------

def _tienda(monkeypatch, base, registro, clave):
    monkeypatch.setenv("DATABASE", str(base))
    monkeypatch.setenv("SECRET_KEY", clave)
    monkeypatch.setenv("REGISTRO_ARCHIVO", str(registro))
    monkeypatch.setenv("PROXIES", "1")  # la IP real llega en X-Forwarded-For desde el portero
    monkeypatch.delenv("PAGO_SIMULADO", raising=False)
    from tienda import create_app

    app = create_app()
    return app


@pytest.fixture
def tiendas(tmp_path, monkeypatch):
    from tienda import seguridad

    seguridad._intentos.clear()
    sembrar(tmp_path / "copia.db")
    real = Contador(_tienda(monkeypatch, tmp_path / "real.db", tmp_path / "real.jsonl", "clave-real-" + "r" * 40))
    copia = Contador(_tienda(monkeypatch, tmp_path / "copia.db", tmp_path / "copia.jsonl", "clave-copia-" + "c" * 40))
    servidores = {"real": Servidor(real), "copia": Servidor(copia)}
    yield {
        "real": real, "copia": copia,
        "url_real": servidores["real"].url, "url_copia": servidores["copia"].url,
        "db_real": str(tmp_path / "real.db"), "db_copia": str(tmp_path / "copia.db"),
        "decisiones": str(tmp_path / "decisiones.jsonl"), "registro_real": str(tmp_path / "real.jsonl"),
    }
    for servidor in servidores.values():
        servidor.cerrar()
    seguridad._intentos.clear()


@pytest.fixture
def portero(tiendas):
    return Portero(tiendas["url_real"], tiendas["url_copia"], lista_blanca="198.51.100.0/24, 192.0.2.9",
                   archivo_decisiones=tiendas["decisiones"])


# === 1. Decisión (función pura) ===========================================================

ATAQUES_SEGUROS = [
    ("GET", "/.env", "", {}, "trampa"),
    ("GET", "/.git/config", "", {}, "trampa"),
    ("GET", "/", "q=%27%20OR%201%3D1--", {}, "sqli"),
    ("GET", "/", "q=1%20UNION%20SELECT%20password_hash%20FROM%20usuarios", {}, "sqli"),
    ("GET", "/", "q=%3Cscript%3Ealert(1)%3C/script%3E", {}, "xss"),
    ("GET", "/static/../../etc/passwd", "", {}, "traversal"),
    ("GET", "/static/img", "archivo=../../etc/passwd", {}, "traversal"),
    ("GET", "/", "", {"user-agent": "sqlmap/1.8#stable (https://sqlmap.org)"}, "scanner"),
    ("GET", "/", "", {"user-agent": "Mozilla/5.00 (Nikto/2.5.0)"}, "scanner"),
    ("GET", "/phpmyadmin/", "", {}, "ruta_sensible"),
]


@pytest.mark.parametrize("metodo,ruta,query,headers,esperada", ATAQUES_SEGUROS)
def test_ataque_seguro_se_desvia(metodo, ruta, query, headers, esperada):
    d = decidir("203.0.113.66", metodo, ruta, query, headers, "", b"", set(), [])
    assert d["destino"] == COPIA and d["marcar"]
    assert esperada in d["seguras"]


FORMULARIO = "application/x-www-form-urlencoded"
NORMALES = [
    ("GET", "/", "", "", b""),
    ("GET", "/", "q=mate", "", b""),
    ("GET", "/", "q=dulce+de+leche&min=100&max=5000&orden=precio_asc", "", b""),
    ("GET", "/productos/2", "", "", b""),
    ("GET", "/pedidos/5", "", "", b""),            # dudoso (podría ser IDOR): a la real
    ("GET", "/login", "siguiente=/perfil/", "", b""),
    ("POST", "/login", "", FORMULARIO, b"email=maria%40correo.test&clave=Clave%27%23segura2026&csrf=abc"),
    ("POST", "/registro", "", FORMULARIO, b"email=x%40y.test&clave=a%27--b%27%20or%201%3D1&nombre=O%27Connor&csrf=a"),
    ("POST", "/perfil/", "", FORMULARIO,
     "nombre=Mar%C3%ADa+O%27Connor&direccion=Av.+18+de+Julio+1234%2C+apto+5+%27B%27+--+timbre&csrf=a".encode()),
    ("POST", "/resenas/2", "", FORMULARIO, b"texto=Excelente+%27de+verdad%27+--+10%2F10+%231&csrf=a"),
    ("POST", "/carrito/agregar", "", FORMULARIO, b"producto_id=2&cantidad=-1&csrf=a"),   # dudoso: solo se anota
    ("POST", "/carrito/cupon", "", FORMULARIO, b"codigo=BIENVENIDA10&csrf=a"),
    ("POST", "/perfil/", "", FORMULARIO, b"nombre=Ana&direccion=Calle+1&rol=admin&csrf=a"),       # dudoso
]


@pytest.mark.parametrize("metodo,ruta,query,tipo,cuerpo", NORMALES)
def test_cliente_normal_o_dudoso_va_a_la_real(metodo, ruta, query, tipo, cuerpo):
    headers = {"user-agent": NAVEGADOR, "referer": "http://127.0.0.1:9000/?q=mate"}
    d = decidir("203.0.113.10", metodo, ruta, query, headers, tipo, cuerpo, set(), [])
    assert d["destino"] == REAL and not d["marcar"], d


def test_inyeccion_fuerte_en_el_formulario_si_se_desvia():
    cuerpo = b"texto=1%27+UNION+SELECT+email%2C+password_hash+FROM+usuarios--&csrf=a"
    d = decidir("203.0.113.67", "POST", "/resenas/2", "", {}, FORMULARIO, cuerpo, set(), [])
    assert d["destino"] == COPIA and "sqli" in d["seguras"]
    cuerpo = b"nombre=%3Cscript%3Ealert(1)%3C%2Fscript%3E&direccion=Calle+1&csrf=a"
    d = decidir("203.0.113.67", "POST", "/perfil/", "", {}, FORMULARIO, cuerpo, set(), [])
    assert d["destino"] == COPIA and "xss" in d["seguras"]


def test_lo_dudoso_se_anota_pero_no_desvia():
    seguras, todas = etiquetar("POST", "/carrito/agregar", "", {}, FORMULARIO, b"producto_id=2&cantidad=-5")
    assert seguras == [] and "precio" in todas


def test_ip_marcada_y_lista_blanca_en_la_decision():
    blanca, invalidas = leer_lista_blanca("198.51.100.0/24, 192.0.2.9, cualquiera")
    assert invalidas == ["cualquiera"]
    # Marcada: hasta lo más normal va a la copia.
    d = decidir("203.0.113.66", "GET", "/", "", {}, "", b"", {"203.0.113.66"}, blanca)
    assert d["destino"] == COPIA and d["motivo"] == "ip_marcada"
    # Lista blanca: ni un ataque claro la desvía (ni la marca).
    for ip in ("198.51.100.44", "192.0.2.9"):
        d = decidir(ip, "GET", "/.env", "", {"user-agent": "sqlmap"}, "", b"", set(), blanca)
        assert d["destino"] == REAL and d["motivo"] == "lista_blanca" and not d["marcar"]


# === 2. Recorrido completo de un cliente normal, a través del portero ======================

def test_recorrido_completo_de_un_cliente_nunca_se_desvia(portero, tiendas):
    ip = "203.0.113.10"
    c = cliente_desde(portero, ip)
    c.environ_base["HTTP_REFERER"] = "http://127.0.0.1:9000/"

    # Registro, salir y volver a entrar.
    r = post(c, "/registro", {"email": EMAIL, "clave": CLAVE, "nombre": NOMBRE}, pagina="/registro")
    assert r.status_code == 302
    assert post(c, "/logout", {}, pagina="/").status_code == 302
    r = post(c, "/login", {"email": EMAIL, "clave": CLAVE})
    assert r.status_code == 302, "el login con la clave rara debería andar"

    # Catálogo, búsqueda y detalle.
    assert c.get("/").status_code == 200
    r = c.get("/?q=mate")
    assert r.status_code == 200 and "Mate de calabaza" in r.get_data(as_text=True)
    assert c.get("/?q=dulce de leche&orden=precio_asc").status_code == 200
    assert c.get("/productos/2").status_code == 200

    # Perfil con dirección (la pide el checkout).
    r = post(c, "/perfil/", {"nombre": NOMBRE, "direccion": DIRECCION}, pagina="/perfil/")
    assert r.status_code == 302

    # Carrito, cupón y checkout.
    assert post(c, "/carrito/agregar", {"producto_id": "2", "cantidad": "1"}, pagina="/carrito/").status_code == 302
    assert post(c, "/carrito/agregar", {"producto_id": "5", "cantidad": "2"}, pagina="/carrito/").status_code == 302
    assert c.get("/carrito/").status_code == 200
    assert post(c, "/carrito/cupon", {"codigo": "BIENVENIDA10"}, pagina="/carrito/").status_code == 302
    r = post(c, "/pedidos/checkout", {}, pagina="/carrito/")
    assert r.status_code == 302 and "/pagar" in r.headers["Location"]
    assert c.get(r.headers["Location"]).status_code == 200
    assert c.get("/pedidos/").status_code == 200
    assert c.get("/perfil/").status_code == 200

    # Pago confirmado por la pasarela (no pasa por el portero ni viene de la IP del cliente):
    # se marca pagado en la base real, porque solo puede reseñar quien pagó el producto.
    with sqlite3.connect(tiendas["db_real"]) as conexion:
        conexion.execute("UPDATE pedidos SET estado = 'pagada', pagado = CURRENT_TIMESTAMP WHERE estado = 'pendiente'")
    assert filas(tiendas["db_real"], "SELECT estado FROM pedidos") == [("pagada",)]

    # Reseña con comillas y guiones.
    assert post(c, "/resenas/2", {"texto": RESENA}, pagina="/productos/2").status_code == 302
    assert "Excelente mate" in c.get("/productos/2").get_data(as_text=True)

    # NINGUNA petición se desvió.
    todas = decisiones(tiendas["decisiones"], ip)
    assert len(todas) > 20
    desviadas = [d for d in todas if d["destino"] != REAL]
    assert desviadas == [], f"falso positivo: {desviadas}"
    assert tiendas["copia"].veces == 0

    # Todo quedó en la base REAL, nada en la copia.
    assert filas(tiendas["db_real"], "SELECT nombre, direccion FROM usuarios WHERE email = ?", (EMAIL,)) == [(NOMBRE, DIRECCION)]
    assert filas(tiendas["db_copia"], "SELECT 1 FROM usuarios WHERE email = ?", (EMAIL,)) == []
    assert filas(tiendas["db_real"], "SELECT COUNT(*) FROM pedidos")[0][0] == 1
    assert filas(tiendas["db_real"], "SELECT texto FROM resenas") == [(RESENA,)]

    # La tienda real vio la IP verdadera del cliente (X-Forwarded-For del portero).
    with open(tiendas["registro_real"], encoding="utf-8") as f:
        assert {json.loads(linea)["ip"] for linea in f} == {ip}

    # Y en las decisiones no hay contraseñas ni tokens.
    with open(tiendas["decisiones"], encoding="utf-8") as f:
        texto = f.read()
    assert CLAVE not in texto and "segura2026" not in texto and '"csrf"' not in texto


# === 3. Ataques a través del portero ======================================================

@pytest.mark.parametrize("ruta,query,ua", [
    ("/.env", "", NAVEGADOR),
    ("/", "q=' OR 1=1--", NAVEGADOR),
    ("/", "q=<script>alert(1)</script>", NAVEGADOR),
    ("/static/../../etc/passwd", "", NAVEGADOR),
    ("/", "", "sqlmap/1.8.2#stable (https://sqlmap.org)"),
])
def test_ataque_va_a_la_copia_y_la_ip_queda_marcada(portero, tiendas, ruta, query, ua):
    ip = "203.0.113.66"
    c = cliente_desde(portero, ip)
    c.environ_base["HTTP_USER_AGENT"] = ua
    r = c.get(ruta, query_string=query)
    assert r.status_code < 500
    assert tiendas["copia"].veces == 1 and tiendas["real"].veces == 0

    # Después navega "normal" y hasta se registra: sigue todo en la copia.
    # (Con el mismo User-Agent: la marca es IP + navegador; otro navegador de la misma IP
    # es otra persona, ver test_portero_sombra.py.)
    assert c.get("/").status_code == 200
    r = post(c, "/registro", {"email": "atacante@malo.test", "clave": "clave-larga-123", "nombre": "x"},
             pagina="/registro")
    assert r.status_code == 302
    assert tiendas["real"].veces == 0
    assert filas(tiendas["db_real"], "SELECT 1 FROM usuarios WHERE email = 'atacante@malo.test'") == []
    assert filas(tiendas["db_copia"], "SELECT 1 FROM usuarios WHERE email = 'atacante@malo.test'") == [(1,)]
    # La copia tiene los usuarios ficticios (no hay ningún dato real ahí).
    assert filas(tiendas["db_copia"], "SELECT COUNT(*) FROM usuarios WHERE email LIKE '%example.%'")[0][0] >= 15

    todas = decisiones(tiendas["decisiones"], ip)
    assert todas[0]["motivo"] == "ataque" and todas[0]["destino"] == COPIA
    assert all(d["destino"] == COPIA for d in todas)
    assert {d["motivo"] for d in todas[1:]} == {"ip_marcada"}

    # Otro visitante al mismo tiempo sigue yendo a la real.
    assert cliente_desde(portero, "203.0.113.10").get("/").status_code == 200
    assert tiendas["real"].veces == 1


def test_x_forwarded_for_falso_no_sirve_para_esquivar(portero, tiendas):
    # Sin proxies de confianza, el header lo pone cualquiera: se ignora.
    c = cliente_desde(portero, "203.0.113.66")
    c.environ_base["HTTP_X_FORWARDED_FOR"] = "192.0.2.9"   # IP de la lista blanca
    c.get("/.env")
    assert tiendas["copia"].veces == 1 and tiendas["real"].veces == 0
    assert decisiones(tiendas["decisiones"])[0]["ip"] == "203.0.113.66"


def test_lista_blanca_nunca_se_desvia(portero, tiendas):
    c = cliente_desde(portero, "192.0.2.9")
    c.environ_base["HTTP_USER_AGENT"] = "sqlmap/1.8"
    for ruta, query in (("/.env", ""), ("/", "q=' OR 1=1--"), ("/", "")):
        assert c.get(ruta, query_string=query).status_code < 500
    assert tiendas["copia"].veces == 0 and tiendas["real"].veces == 3
    assert {d["motivo"] for d in decisiones(tiendas["decisiones"])} == {"lista_blanca"}


def test_copia_caida_da_error_generico_y_nunca_la_real(tiendas):
    portero = Portero(tiendas["url_real"], f"http://127.0.0.1:{puerto_cerrado()}",
                      archivo_decisiones=tiendas["decisiones"], timeout=2)
    c = cliente_desde(portero, "203.0.113.66")
    r = c.get("/.env")
    assert r.status_code == 502
    texto = r.get_data(as_text=True)
    assert "Servicio no disponible" in texto and "Traceback" not in texto and "127.0.0.1" not in texto
    # Ya marcado: lo "normal" tampoco va a la real.
    assert c.get("/").status_code == 502
    assert tiendas["real"].veces == 0
    assert [d["status"] for d in decisiones(tiendas["decisiones"])] == [502, 502]


# === 4. El reenvío no cambia nada =====================================================

def _eco(environ, start_response):
    """App de prueba: devuelve lo que recibió y pone dos cookies."""
    largo = int(environ.get("CONTENT_LENGTH") or 0)
    datos = {
        "metodo": environ["REQUEST_METHOD"],
        "ruta": environ["PATH_INFO"],
        "query": environ["QUERY_STRING"],
        "cuerpo": environ["wsgi.input"].read(largo).decode(),
        "xff": environ.get("HTTP_X_FORWARDED_FOR"),
        "host": environ.get("HTTP_HOST"),
        "cookie": environ.get("HTTP_COOKIE"),
        "propio": environ.get("HTTP_X_PROPIO"),
    }
    cuerpo = json.dumps(datos).encode()
    start_response("201 Created", [
        ("Content-Type", "application/json"),
        ("Set-Cookie", "uno=1; Path=/; HttpOnly"),
        ("Set-Cookie", "dos=2; Path=/; SameSite=Lax"),
        ("X-De-La-Tienda", "si"),
    ])
    return [cuerpo]


@pytest.fixture
def eco(tmp_path):
    servidor = Servidor(_eco)
    yield Portero(servidor.url, servidor.url, archivo_decisiones=str(tmp_path / "d.jsonl"))
    servidor.cerrar()


def test_reenvio_conserva_metodo_ruta_query_cuerpo_y_headers(eco):
    c = cliente_desde(eco, "203.0.113.10")
    c.set_cookie("sesion", "abc")
    r = c.put("/algo/raro", query_string="a=1&b=dos%20palabras", data=b"hola mundo",
              headers={"X-Propio": "valor", "X-Forwarded-For": "6.6.6.6"})
    assert r.status_code == 201 and r.headers["X-De-La-Tienda"] == "si"
    datos = r.get_json()
    assert datos["metodo"] == "PUT" and datos["ruta"] == "/algo/raro"
    assert datos["query"] == "a=1&b=dos%20palabras" and datos["cuerpo"] == "hola mundo"
    assert datos["xff"] == "203.0.113.10", "X-Forwarded-For lleva solo la IP real"
    assert datos["propio"] == "valor" and datos["cookie"] == "sesion=abc" and datos["host"]
    # Las dos cookies llegan al visitante.
    cookies = r.headers.getlist("Set-Cookie")
    assert len(cookies) == 2 and cookies[0].startswith("uno=1") and cookies[1].startswith("dos=2")


def test_cuerpo_mas_grande_que_la_tienda_se_corta(eco):
    c = cliente_desde(eco, "203.0.113.10")
    r = c.post("/", data=b"x" * (LIMITE_CUERPO + 1))
    assert r.status_code == 413
