"""Pruebas de seguridad del propio portero (portero/portero.py).

Cada prueba corresponde a una falla encontrada auditando el portero:
- headers de esquema/prefijo que gunicorn de las tiendas cree si vienen del portero;
- SCRIPT_NAME puesto por el visitante: la decisión miraba otra ruta que la reenviada;
- redirects que filtraban 127.0.0.1:9001/9002 (y así delataban la copia) o un Host falso;
- CONNECT/TRACE reenviados; cuerpo cortado o lento; conexiones lentas (slowloris).

Las tiendas son apps "eco" chicas (dicen qué recibieron) en puertos libres de 127.0.0.1.
Las últimas pruebas levantan el portero de verdad con gunicorn y su configuración.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest
from werkzeug.serving import make_server
from werkzeug.test import Client, EnvironBuilder, run_wsgi_app

from portero.portero import Portero

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- Ayudas -------------------------------------------------------------------------

class Eco:
    """Tienda de prueba: cuenta visitas y devuelve en JSON lo que recibió.
    /redirigir arma un redirect absoluto con el Host recibido (como hace Werkzeug con la barra final)."""

    def __init__(self, nombre):
        self.nombre = nombre
        self.visitas = []
        self.servidor = make_server("127.0.0.1", 0, self, threaded=True)
        self.netloc = f"127.0.0.1:{self.servidor.server_port}"
        self.url = f"http://{self.netloc}"
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def __call__(self, environ, start_response):
        largo = int(environ.get("CONTENT_LENGTH") or 0)
        datos = {
            "tienda": self.nombre,
            "metodo": environ["REQUEST_METHOD"],
            "ruta": environ["PATH_INFO"],
            "esquema": environ["wsgi.url_scheme"],
            "cuerpo": environ["wsgi.input"].read(largo).decode("latin-1"),
            "headers": {k[5:].replace("_", "-").lower(): v for k, v in environ.items() if k.startswith("HTTP_")},
        }
        self.visitas.append(datos)
        headers = [("Content-Type", "application/json")]
        status = "200 OK"
        if datos["ruta"] == "/redirigir":
            status = "308 Permanent Redirect"
            headers.append(("Location", f"http://{environ.get('HTTP_HOST', '')}/destino?a=1"))
        elif datos["ruta"] == "/afuera":
            status = "302 Found"
            headers.append(("Location", "https://pagos.ejemplo.invalid/volver"))
        elif datos["ruta"] == "/doble-barra":
            status = "302 Found"
            headers.append(("Location", f"http://{environ.get('HTTP_HOST', '')}//otro.ejemplo.invalid/x"))
        cuerpo = json.dumps(datos).encode()
        start_response(status, headers)
        return [cuerpo]

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture(autouse=True)
def modo_activo(monkeypatch):
    """Estas pruebas miran el desvío a la copia: el portero tiene que estar en modo activo
    (sin PORTERO_MODO queda en sombra y nunca desvía)."""
    monkeypatch.setenv("PORTERO_MODO", "activo")


@pytest.fixture
def ecos(tmp_path):
    real, copia = Eco("real"), Eco("copia")
    portero = Portero(real.url, copia.url, archivo_decisiones=str(tmp_path / "decisiones.jsonl"))
    yield portero, real, copia
    real.cerrar()
    copia.cerrar()


class Visitante(Client):
    """Cliente de pruebas con IP propia en cada petición."""

    def __init__(self, app, ip):
        super().__init__(app)
        self.base = {"REMOTE_ADDR": ip, "HTTP_USER_AGENT": "Mozilla/5.0"}

    def open(self, *args, **kwargs):
        kwargs["environ_base"] = {**self.base, **kwargs.get("environ_base", {})}
        return super().open(*args, **kwargs)


def visitante(portero, ip="203.0.113.10"):
    return Visitante(portero, ip)


def llamar(portero, environ):
    """Llama al portero con un environ armado a mano (por ejemplo, sin Host)."""
    iterable, status, headers = run_wsgi_app(portero, environ, buffered=True)
    return status, headers, b"".join(iterable)


def decisiones(archivo):
    with open(archivo, encoding="utf-8") as f:
        return [json.loads(linea) for linea in f]


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# === 1. Headers que solo pone un proxy ==============================================

def test_headers_de_esquema_y_prefijo_del_visitante_no_llegan_a_la_tienda(ecos):
    # gunicorn (adelante de las tiendas) les cree a X-Forwarded-Ssl/-Protocol que vienen de
    # 127.0.0.1, o sea, del portero: si pasaran, el visitante elegiría https/HSTS en la tienda.
    portero, real, _copia = ecos
    falsos = {
        "X-Forwarded-Ssl": "on", "X-Forwarded-Protocol": "ssl", "X-Forwarded-Proto": "https",
        "X-Forwarded-Port": "443", "X-Forwarded-Prefix": "//evil.example", "X-Forwarded-Host": "evil.example",
        "X-Forwarded-Server": "evil", "X-Original-Url": "/admin", "X-Rewrite-Url": "/admin",
        "Front-End-Https": "on", "X-Url-Scheme": "https", "X-Real-Ip": "192.0.2.9",
        "True-Client-Ip": "192.0.2.9", "Script-Name": "/x", "Forwarded": "for=192.0.2.9;proto=https",
    }
    r = visitante(portero).get("/", headers=falsos)
    assert r.status_code == 200
    recibidos = real.visitas[-1]["headers"]
    for nombre in falsos:
        if nombre.lower() not in ("x-forwarded-proto",):
            assert nombre.lower() not in recibidos, f"{nombre} llegó a la tienda"
    assert recibidos["x-forwarded-proto"] == "http"
    assert recibidos["x-forwarded-for"] == "203.0.113.10"


def test_https_que_gunicorn_creyo_de_un_header_del_visitante_no_vale(ecos):
    # Detrás de un túnel todo llega desde 127.0.0.1 y gunicorn pone wsgi.url_scheme=https
    # si ve X-Forwarded-Ssl: on. Sin PORTERO_PROXIES, eso lo eligió el visitante.
    portero, real, _copia = ecos
    visitante(portero, "127.0.0.1").get("/", headers={"X-Forwarded-Ssl": "on"},
                                         environ_overrides={"wsgi.url_scheme": "https"})
    assert real.visitas[-1]["headers"]["x-forwarded-proto"] == "http"


# === 2. La decisión mira la misma ruta que recibe la tienda ===========================

def test_script_name_puesto_por_el_visitante_no_esconde_la_ruta_trampa(ecos):
    # gunicorn deja que "SCRIPT_NAME: /.git" (desde 127.0.0.1) recorte PATH_INFO a "/config",
    # pero a la tienda se reenvía la línea original /.git/config.
    portero, real, copia = ecos
    r = visitante(portero).get("/.git/config", environ_overrides={"SCRIPT_NAME": "/.git", "PATH_INFO": "/config"})
    assert r.get_json()["tienda"] == "copia"
    assert copia.visitas[-1]["ruta"] == "/.git/config" and not real.visitas
    assert decisiones(portero.archivo)[-1]["ruta"] == "/.git/config"


def test_path_info_cambiado_no_esconde_la_ruta_trampa(ecos):
    portero, real, _copia = ecos
    r = visitante(portero).get("/.env", environ_overrides={"PATH_INFO": "/"})
    assert r.get_json()["tienda"] == "copia" and not real.visitas


def test_ruta_con_acentos_y_espacios_se_decide_y_reenvia_igual(ecos):
    portero, real, _copia = ecos
    r = visitante(portero).get("/búsqueda de mate")
    assert r.get_json()["tienda"] == "real"
    assert decisiones(portero.archivo)[-1]["ruta"] == "/búsqueda de mate"
    assert real.visitas[-1]["ruta"].encode("latin-1").decode() == "/búsqueda de mate"


# === 3. No es un proxy abierto ========================================================

def test_url_absoluta_en_la_linea_no_sale_a_otro_host(ecos):
    portero, real, copia = ecos
    environ = EnvironBuilder(path="/.env", headers={"Host": "169.254.169.254"},
                             environ_base={"REMOTE_ADDR": "203.0.113.20"}).get_environ()
    environ["RAW_URI"] = environ["REQUEST_URI"] = "http://169.254.169.254/.env"
    status, _headers, cuerpo = llamar(portero, environ)
    assert status.startswith("200")
    datos = json.loads(cuerpo)
    # Va a una de nuestras tiendas (la copia: /.env es trampa), con la ruta sola.
    assert datos["tienda"] == "copia" and datos["ruta"] == "/.env" and not real.visitas
    assert len(copia.visitas) == 1


def test_ruta_que_empieza_con_doble_barra_queda_como_ruta(ecos):
    portero, real, _copia = ecos
    environ = EnvironBuilder(path="/", environ_base={"REMOTE_ADDR": "203.0.113.21"}).get_environ()
    environ["RAW_URI"] = environ["REQUEST_URI"] = "//evil.example/x"
    status, _headers, cuerpo = llamar(portero, environ)
    assert status.startswith("200") and json.loads(cuerpo)["tienda"] == "real"
    # Llega a NUESTRA tienda como ruta (la tienda le contesta 404); nunca se conecta a evil.example.
    assert real.visitas[-1]["headers"]["host"] != "evil.example"


@pytest.mark.parametrize("metodo", ["CONNECT", "TRACE", "PROPFIND"])
def test_metodos_raros_no_se_reenvian(ecos, metodo):
    portero, real, copia = ecos
    r = visitante(portero).open("/", method=metodo)
    assert r.status_code == 405
    assert not real.visitas and not copia.visitas
    assert decisiones(portero.archivo)[-1]["motivo"] == "metodo_no_permitido"


# === 4. Redirects que no filtran nada ===================================================

def test_pedido_sin_host_no_filtra_el_puerto_interno_en_el_redirect(ecos):
    # HTTP/1.0 sin Host: http.client ponía "Host: 127.0.0.1:9001" (o :9002 en la copia) y la
    # tienda lo devolvía en Location. Eso delata la dirección interna y si es la real o la copia.
    portero, real, copia = ecos
    for ruta, eco in (("/redirigir", real), ("/.env", copia)):
        environ = EnvironBuilder(path=ruta, environ_base={"REMOTE_ADDR": "203.0.113.30"}).get_environ()
        del environ["HTTP_HOST"]
        _status, headers, _cuerpo = llamar(portero, environ)
        assert eco.visitas[-1]["headers"]["host"] not in (real.netloc, copia.netloc)
    environ = EnvironBuilder(path="/redirigir", environ_base={"REMOTE_ADDR": "203.0.113.30"}).get_environ()
    del environ["HTTP_HOST"]
    status, headers, _cuerpo = llamar(portero, environ)
    assert status.startswith("308")
    location = dict(headers)["Location"]
    assert location == "/destino?a=1"
    assert real.netloc not in location and copia.netloc not in location


def test_location_con_un_puerto_interno_se_pasa_a_relativo(ecos):
    portero, _real, copia = ecos
    for interno in (portero.destinos["real"].netloc, copia.netloc):
        assert portero.location_segura(f"http://{interno}/carrito/", "tienda.ejemplo") == "/carrito/"


def test_host_falso_no_vuelve_en_el_redirect(ecos):
    portero, _real, _copia = ecos
    r = visitante(portero).get("/redirigir", headers={"Host": "evil.example"})
    assert r.status_code == 308 and r.headers["Location"] == "/destino?a=1"


def test_redirects_legitimos_quedan_igual(ecos):
    portero, _real, _copia = ecos
    c = visitante(portero)
    assert c.get("/afuera").headers["Location"] == "https://pagos.ejemplo.invalid/volver"
    # "//otro..." relativo sería un redirect a otro sitio: se deja absoluto.
    assert c.get("/doble-barra").headers["Location"].startswith("http://")


# === 5. Cuerpo cortado o lento ========================================================

class EntradaLenta:
    def read(self, *_):
        raise socket.timeout("timed out")


def test_cuerpo_lento_da_408_y_no_llega_a_la_tienda(ecos):
    portero, real, copia = ecos
    environ = EnvironBuilder(path="/buscar", method="POST", data=b"abc",
                             environ_base={"REMOTE_ADDR": "203.0.113.40"}).get_environ()
    environ["CONTENT_LENGTH"] = "1000"
    environ["wsgi.input"] = EntradaLenta()
    status, _headers, cuerpo = llamar(portero, environ)
    assert status.startswith("408") and b"Traceback" not in cuerpo
    assert not real.visitas and not copia.visitas
    assert decisiones(portero.archivo)[-1]["motivo"] == "cuerpo_incompleto"


def test_cuerpo_cortado_no_se_reenvia_a_medias(ecos):
    portero, real, copia = ecos
    environ = EnvironBuilder(path="/buscar", method="POST", data=b"abc",
                             environ_base={"REMOTE_ADDR": "203.0.113.41"}).get_environ()
    environ["CONTENT_LENGTH"] = "1000"   # anunció 1000 bytes y mandó 3
    status, _headers, _cuerpo = llamar(portero, environ)
    assert status.startswith("408")
    assert not real.visitas and not copia.visitas


# === 6. El portero de verdad, con gunicorn y su configuración ===============================

@pytest.fixture
def portero_gunicorn(tmp_path):
    pytest.importorskip("gunicorn")
    real, copia = Eco("real"), Eco("copia")
    puerto = puerto_libre()
    entorno = {
        **os.environ,
        "PORTERO_REAL": real.url, "PORTERO_COPIA": copia.url,
        "PORTERO_DECISIONES": str(tmp_path / "decisiones.jsonl"),
        "PORTERO_LECTURA": "1",
        "PORTERO_MODO": "activo",
    }
    proceso = subprocess.Popen(
        [sys.executable, "-m", "gunicorn", "--config", os.path.join(RAIZ, "portero", "gunicorn_portero.py"),
         "--workers", "1", "--threads", "2", "--log-level", "critical",
         "--bind", f"127.0.0.1:{puerto}", "portero.portero:crear_app()"],
        cwd=RAIZ, env=entorno, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", puerto), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("el portero no arrancó")
        yield puerto, real, copia
    finally:
        proceso.terminate()
        try:
            proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proceso.kill()
        real.cerrar()
        copia.cerrar()


def crudo(puerto, datos, espera=5):
    with socket.create_connection(("127.0.0.1", puerto), timeout=espera) as s:
        s.sendall(datos)
        respuesta = b""
        while True:
            parte = s.recv(65536)
            if not parte:
                return respuesta
            respuesta += parte


def test_gunicorn_del_portero_no_cree_script_name_ni_esquema_del_visitante(portero_gunicorn):
    puerto, real, copia = portero_gunicorn
    respuesta = crudo(puerto, b"GET /.git/config HTTP/1.1\r\nHost: tienda.ejemplo\r\nSCRIPT_NAME: /.git\r\n"
                              b"X-Forwarded-Ssl: on\r\nConnection: close\r\n\r\n")
    assert respuesta.startswith(b"HTTP/1.1 200")
    assert not real.visitas and copia.visitas[-1]["ruta"] == "/.git/config"
    assert copia.visitas[-1]["headers"]["x-forwarded-proto"] == "http"


def test_conexiones_lentas_no_dejan_al_portero_sin_hilos(portero_gunicorn):
    # Slowloris: conexiones que mandan los headers a medias y se quedan calladas.
    # Con 2 hilos y sin tope de lectura, el portero quedaba tomado para siempre.
    puerto, real, _copia = portero_gunicorn
    lentas = []
    try:
        for _ in range(6):
            s = socket.create_connection(("127.0.0.1", puerto))
            s.sendall(b"GET / HTTP/1.1\r\nHost: tienda.ejemplo\r\n")
            lentas.append(s)
        time.sleep(0.5)
        inicio = time.monotonic()
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/", timeout=10) as r:
            assert r.status == 200
        assert time.monotonic() - inicio < 10
        # La conexión lenta se corta (no queda abierta para siempre).
        lentas[0].settimeout(10)
        try:
            cortada = lentas[0].recv(100) == b""
        except ConnectionResetError:
            cortada = True
        assert cortada
    finally:
        for s in lentas:
            s.close()
    assert real.visitas


def test_cuerpo_gota_a_gota_se_corta_con_408(portero_gunicorn):
    puerto, real, copia = portero_gunicorn
    respuesta = crudo(puerto, b"POST /buscar HTTP/1.1\r\nHost: tienda.ejemplo\r\nContent-Type: text/plain\r\n"
                              b"Content-Length: 1000\r\n\r\nabc", espera=10)
    assert respuesta.startswith(b"HTTP/1.1 408")
    assert not real.visitas and not copia.visitas
