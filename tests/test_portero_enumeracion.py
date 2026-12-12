"""Pruebas del detector de enumeración (portero/enumeracion.py) y del aviso legal del pie.

- Quien recorre 8 pedidos o rutas /admin distintas, o junta 15 respuestas 404 en 60 s:
  en modo activo queda marcado (va a la copia); en sombra solo se anota.
- Un cliente normal (sus 3 pedidos + catálogo, con el favicon que pide el navegador) nunca llega.
- La memoria del detector no crece sin tope.
"""

import re
import threading

import pytest
from werkzeug.serving import make_server
from werkzeug.test import Client

from portero.enumeracion import DetectorEnumeracion, objetivo_de
from portero.politica import ACTIVO, SOMBRA
from portero.reglas import REAL
from tests.test_portero_sombra import (  # noqa: F401  (tiendas_de_verdad es un fixture)
    CHROME, DE_NAVEGADOR, FIREFOX, decisiones, nuevo_portero, tiendas_de_verdad, visitar,
)

IP = "198.51.100.77"


# --- Tienda mínima: dice quién es; 404 para pedidos ajenos (> 100) y rutas inexistentes ---------

def _tienda(nombre, contador):
    def app(environ, start_response):
        contador[nombre] += 1
        ruta = environ.get("PATH_INFO", "")
        pedido = re.match(r"^/pedidos/(\d+)", ruta)
        if ruta.startswith(("/no-existe", "/favicon.ico")) or (pedido and int(pedido.group(1)) > 100):
            status = "404 Not Found"
        else:
            status = "200 OK"
        start_response(status, [("Content-Type", "text/plain")])
        return [nombre.encode()]
    return app


@pytest.fixture
def tiendas():
    contador = {"real": 0, "copia": 0}
    servidores = {n: make_server("127.0.0.1", 0, _tienda(n, contador), threaded=True) for n in ("real", "copia")}
    for servidor in servidores.values():
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield {"veces": contador, **{n: f"http://127.0.0.1:{s.server_port}" for n, s in servidores.items()}}
    for servidor in servidores.values():
        servidor.shutdown()
        servidor.server_close()


def _fuertes(d):
    return [s for s in d.get("senales", []) if s in ("enumeracion_ids", "muchos_404")]


# === 1. Enumeración: activo marca, sombra solo anota =============================================

def test_enumerar_pedidos_en_activo_marca_y_lo_siguiente_va_a_la_copia(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    for numero in range(1, 8):   # 7 ids distintos: todavía no
        assert visitar(portero, IP, f"/pedidos/{numero}") == "real"
    assert not portero.marcadas.marcado(IP, FIREFOX)
    assert visitar(portero, IP, "/pedidos/8") == "real"   # el 8.º se responde, y queda marcado
    assert portero.marcadas.marcado(IP, FIREFOX)

    todas = decisiones(tmp_path)
    assert all(not _fuertes(d) for d in todas[:7])
    octava = todas[7]
    assert _fuertes(octava) == ["enumeracion_ids"] and octava["marcado"] == "enumeracion"
    assert octava["puntos"] >= 8 and "sospecha" in octava
    assert "enumeracion" in portero.marcadas.lista()[0]["motivo"]

    # Lo siguiente va a la copia; otro navegador de la misma IP sigue en la real.
    assert visitar(portero, IP, "/productos/1") == "copia"
    assert decisiones(tmp_path)[-1]["motivo"] == "ip_marcada"
    assert visitar(portero, IP, "/productos/1", ua=CHROME) == "real"


def test_enumerar_en_sombra_solo_anota(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch)
    assert portero.politica.modo == SOMBRA
    for numero in range(101, 109):
        assert visitar(portero, IP, f"/pedidos/{numero}") == "real"
    assert visitar(portero, IP, "/productos/1") == "real"

    todas = decisiones(tmp_path)
    assert _fuertes(todas[7]) == ["enumeracion_ids"] and todas[7]["marcaria"] == "enumeracion"
    assert all("marcado" not in d for d in todas)
    assert len(portero.marcadas) == 0 and tiendas["veces"]["copia"] == 0
    assert all(d["destino"] == REAL and d["destino_sombra"] == REAL for d in todas)


def test_recorrer_rutas_admin_distintas_marca(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    for ruta in ("/admin/usuarios", "/admin/pedidos", "/admin/config", "/admin/productos/1/editar",
                 "/admin/productos/2/editar", "/admin/productos/3/editar", "/admin/cupones", "/admin/logs"):
        visitar(portero, IP, ruta)
    assert _fuertes(decisiones(tmp_path)[-1]) == ["enumeracion_ids"]
    assert portero.marcadas.marcado(IP, FIREFOX)


@pytest.mark.parametrize("modo", [ACTIVO, None])
def test_quince_404_marcan_en_activo_y_se_anotan_en_sombra(tiendas, tmp_path, monkeypatch, modo):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo=modo)
    for numero in range(15):
        visitar(portero, IP, f"/no-existe-{numero}.php")
    todas = decisiones(tmp_path)
    assert all(not _fuertes(d) for d in todas[:14])
    assert _fuertes(todas[14]) == ["muchos_404"]
    if modo == ACTIVO:
        assert todas[14]["marcado"] == "enumeracion" and portero.marcadas.marcado(IP, FIREFOX)
    else:
        assert todas[14]["marcaria"] == "enumeracion" and len(portero.marcadas) == 0


def test_la_ventana_es_deslizante(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    reloj = [1000.0]
    portero.politica.enumeracion.reloj = lambda: reloj[0]
    for numero in range(1, 8):          # 7 ids...
        visitar(portero, IP, f"/pedidos/{numero}")
        reloj[0] += 5
    reloj[0] += 60                      # ...y pasa más de un minuto
    for numero in range(11, 18):        # otros 7: nunca 8 juntos en 60 s
        visitar(portero, IP, f"/pedidos/{numero}")
        reloj[0] += 5
    assert all(not _fuertes(d) for d in decisiones(tmp_path))
    assert len(portero.marcadas) == 0


def test_lista_blanca_nunca_se_marca(tiendas, tmp_path, monkeypatch):
    monkeypatch.setenv("PORTERO_MODO", "activo")
    monkeypatch.delenv("PORTERO_MEMORIA", raising=False)
    from portero.portero import Portero
    portero = Portero(tiendas["real"], tiendas["copia"], lista_blanca=IP, archivo_decisiones=str(tmp_path / "d.jsonl"))
    for numero in range(1, 12):
        assert visitar(portero, IP, f"/pedidos/{numero}") == "real"
    assert len(portero.marcadas) == 0
    assert all("marcado" not in d for d in decisiones(tmp_path))


def test_umbrales_por_variable_de_entorno(tiendas, tmp_path, monkeypatch, capsys):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo", PORTERO_ENUM_IDS="3",
                            PORTERO_ENUM_404="2", PORTERO_ENUM_SEGUNDOS="30", PORTERO_ENUM_MAX_VISITANTES="50")
    detector = portero.politica.enumeracion
    assert (detector.umbral_ids, detector.umbral_404, detector.segundos, detector.max_visitantes) == (3, 2, 30.0, 50)
    for numero in (1, 2, 3):
        visitar(portero, IP, f"/pedidos/{numero}")
    assert portero.marcadas.marcado(IP, FIREFOX)

    monkeypatch.setenv("PORTERO_ENUM_IDS", "cero")
    monkeypatch.setenv("PORTERO_ENUM_404", "-4")
    otro = DetectorEnumeracion()
    assert (otro.umbral_ids, otro.umbral_404) == (8, 15)
    assert "PORTERO_ENUM_IDS" in capsys.readouterr().err


def test_que_cuenta_como_id():
    assert objetivo_de("/pedidos/5") == objetivo_de("/pedidos/5/pagar") == objetivo_de("/pedidos/005")
    assert objetivo_de("/pedidos/5") != objetivo_de("/pedidos/6")
    assert objetivo_de("/admin/usuarios/") == objetivo_de("/ADMIN/usuarios")
    for ruta in ("/pedidos/", "/pedidos/checkout", "/pedidos/webhook-pago", "/productos/7", "/admin", "/admin/", "/"):
        assert objetivo_de(ruta) is None, ruta


# === 2. Cliente normal: nunca llega al umbral ==================================================

def test_cliente_normal_con_sus_pedidos_y_el_catalogo_nunca_llega(tiendas, tmp_path, monkeypatch):
    """Ritmo de alguien apurado: todo en el mismo minuto, con el favicon (404) en cada página."""
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")

    def pagina(ruta, **kwargs):
        visitar(portero, IP, ruta, **kwargs)
        visitar(portero, IP, "/favicon.ico")   # el navegador lo pide solo (y la tienda no tiene)

    pagina("/")
    pagina("/", query="q=mate")
    for producto in range(1, 21):
        pagina(f"/productos/{producto}")
    for _vuelta in range(3):
        pagina("/pedidos/")
        for pedido in (1, 2, 3):
            pagina(f"/pedidos/{pedido}")
            pagina(f"/pedidos/{pedido}/pagar")
    for typo in range(3):                       # algún link roto o URL mal escrita
        pagina(f"/no-existe-{typo}")
    todas = decisiones(tmp_path)
    assert len(todas) > 80
    assert [d for d in todas if _fuertes(d) or "marcado" in d or "marcaria" in d] == []
    assert len(portero.marcadas) == 0 and tiendas["veces"]["copia"] == 0


@pytest.mark.parametrize("modo", ["activo", None])
def test_cliente_normal_en_la_tienda_de_verdad_compra_3_veces_y_mira_sus_pedidos(
        tiendas_de_verdad, tmp_path, monkeypatch, modo):  # noqa: F811
    portero = nuevo_portero(tiendas_de_verdad, tmp_path, monkeypatch, modo=modo)
    c = Client(portero)
    entorno = {"REMOTE_ADDR": IP, "HTTP_USER_AGENT": CHROME, **DE_NAVEGADOR}

    def get(ruta, **kwargs):
        respuesta = c.get(ruta, environ_base=entorno, **kwargs)
        c.get("/favicon.ico", environ_base=entorno)
        return respuesta

    def post(ruta, datos, pagina):
        token = re.search(r'name="csrf" value="([^"]+)"', get(pagina).get_data(as_text=True)).group(1)
        return c.post(ruta, data={**datos, "csrf": token}, environ_base=entorno)

    assert post("/registro", {"email": "cliente@correo.test", "clave": "Clave-segura-2026",
                              "nombre": "Ana"}, "/registro").status_code == 302
    assert post("/perfil/", {"nombre": "Ana", "direccion": "Av. 18 de Julio 1234"}, "/perfil/").status_code == 302
    pedidos = []
    for producto in (1, 2, 3):
        get(f"/productos/{producto}")
        assert post("/carrito/agregar", {"producto_id": str(producto), "cantidad": "1"}, "/carrito/").status_code == 302
        r = post("/pedidos/checkout", {}, "/carrito/")
        pedidos.append(re.search(r"/pedidos/(\d+)/pagar", r.headers["Location"]).group(1))
    for _vuelta in range(3):
        assert get("/pedidos/").status_code == 200
        for numero in pedidos:
            assert get(f"/pedidos/{numero}").status_code == 200
            get(f"/pedidos/{numero}/pagar")
    for producto in range(1, 13):
        get(f"/productos/{producto}")
    get("/", query_string="q=yerba")

    todas = decisiones(tmp_path)
    assert len(todas) > 60
    assert [d for d in todas if _fuertes(d) or "marcado" in d or "marcaria" in d] == []
    assert all(d["destino"] == REAL for d in todas)
    assert len(portero.marcadas) == 0


# === 3. Memoria acotada ========================================================================

def test_muchas_claves_distintas_no_hacen_crecer_la_memoria():
    detector = DetectorEnumeracion(max_visitantes=100)
    for numero in range(5000):
        detector.registrar(f"10.{numero // 65536}.{numero // 256 % 256}.{numero % 256}", "x" * 10_000,
                           f"/no-existe-{numero}", 404)
        assert len(detector) <= 100
    # Las claves se guardan recortadas (un User-Agent gigante no ocupa más).
    assert all(len(ua) <= 200 and len(ip) <= 45 for ip, ua in detector.visitantes)


def test_los_visitantes_viejos_se_limpian_solos():
    reloj = [0.0]
    detector = DetectorEnumeracion(reloj=lambda: reloj[0])
    for numero in range(500):
        detector.registrar(f"10.0.{numero // 256}.{numero % 256}", "ua", "/pedidos/1", 200)
    assert len(detector) == 500
    reloj[0] += 61
    detector.registrar("10.9.9.9", "ua", "/", 200)   # cualquier visita limpia a los vencidos
    assert len(detector) == 0


def test_la_navegacion_comun_no_ocupa_memoria(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    for numero in range(30):
        visitar(portero, f"198.51.100.{numero}", "/productos/1", ua=f"Navegador {numero}")
    assert len(portero.politica.enumeracion) == 0


def test_un_solo_visitante_no_acumula_sin_tope():
    detector = DetectorEnumeracion()
    for numero in range(10_000):
        detector.registrar(IP, FIREFOX, f"/pedidos/{numero}", 404)
        for visitante in detector.visitantes.values():
            assert len(visitante.ids) < 8 and len(visitante.no_encontradas) < 15


def test_marcas_de_enumeracion_respetan_el_tope_de_la_memoria(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo", PORTERO_MEMORIA_MAX="5",
                            PORTERO_ENUM_IDS="1")
    for numero in range(20):
        visitar(portero, f"198.51.100.{numero}", "/pedidos/1")
    assert len(portero.marcadas) == 5


# === 4. Aviso legal en el pie ==================================================================

AVISO = "Por seguridad, el tráfico de este sitio se registra y monitorea."


@pytest.mark.parametrize("ruta", ["/", "/login", "/registro", "/productos/1"])
def test_el_pie_trae_el_aviso_legal(app, ruta):
    respuesta = app.test_client().get(ruta)
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert AVISO in html and "<footer>" in html


def test_la_copia_tambien_muestra_el_aviso(tiendas_de_verdad):  # noqa: F811
    from urllib.request import urlopen
    with urlopen(tiendas_de_verdad["copia"] + "/") as respuesta:
        assert AVISO in respuesta.read().decode("utf-8")
