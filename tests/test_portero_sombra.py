"""Pruebas del modo sombra, la marca por IP + navegador y el puntaje (portero/politica.py).

- Sombra (por defecto): nunca desvía, pero anota lo que hubiera hecho.
- Activo: desvía de verdad.
- Dos navegadores detrás de la misma IP (wifi de la sede): marcar a uno no toca al otro.
- La marca vence (y se renueva si sigue atacando).
- El puntaje solo anota "sospechoso (N puntos)": nunca desvía.
- Un navegador normal haciendo la compra completa nunca suma puntos ni se desvía.
"""

import json
import re
import sqlite3
import threading
import time

import pytest
from werkzeug.serving import make_server
from werkzeug.test import Client

from portero import estado
from portero.memoria import Memoria, leer_archivo
from portero.politica import ACTIVO, SOMBRA, Politica
from portero.portero import Portero
from portero.reglas import COPIA, REAL, decidir

FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
CURL = "curl/8.5.0"
# Lo que manda un navegador de verdad además del User-Agent.
DE_NAVEGADOR = {"HTTP_ACCEPT_LANGUAGE": "es-UY,es;q=0.9", "HTTP_SEC_FETCH_SITE": "same-origin",
                "HTTP_SEC_FETCH_MODE": "navigate", "HTTP_SEC_FETCH_DEST": "document"}
IP_SEDE = "203.0.113.50"   # la IP pública del wifi, compartida


# --- Tiendas mínimas que dicen quiénes son ------------------------------------------------

def _tienda(nombre, contador):
    def app(environ, start_response):
        contador[nombre] += 1
        ruta = environ.get("PATH_INFO", "")
        if ruta.startswith("/pedidos/webhook-pago"):
            status = "400 Bad Request"
        elif re.match(r"^/pedidos/\d+$", ruta) and int(ruta.rsplit("/", 1)[1]) > 100:
            status = "404 Not Found"   # pedido ajeno o que no existe
        else:
            status = "200 OK"
        start_response(status, [("Content-Type", "text/plain")])
        return [nombre.encode()]
    return app


@pytest.fixture
def tiendas():
    contador = {"real": 0, "copia": 0}
    servidores = {}
    for nombre in ("real", "copia"):
        servidor = make_server("127.0.0.1", 0, _tienda(nombre, contador), threaded=True)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servidores[nombre] = servidor
    yield {"veces": contador, **{n: f"http://127.0.0.1:{s.server_port}" for n, s in servidores.items()}}
    for servidor in servidores.values():
        servidor.shutdown()
        servidor.server_close()


def nuevo_portero(tiendas, tmp_path, monkeypatch, modo=None, **entorno):
    if modo is None:
        monkeypatch.delenv("PORTERO_MODO", raising=False)
    else:
        monkeypatch.setenv("PORTERO_MODO", modo)
    monkeypatch.delenv("PORTERO_MEMORIA", raising=False)
    for clave, valor in entorno.items():
        monkeypatch.setenv(clave, valor)
    return Portero(tiendas["real"], tiendas["copia"], archivo_decisiones=str(tmp_path / "d.jsonl"))


def visitar(portero, ip, ruta, ua=FIREFOX, metodo="GET", query="", extra=None, **kwargs):
    environ = {"REMOTE_ADDR": ip, "HTTP_USER_AGENT": ua, **DE_NAVEGADOR}
    if ua is None:
        del environ["HTTP_USER_AGENT"]
    environ.update(extra or {})
    respuesta = Client(portero).open(ruta, method=metodo, query_string=query, environ_base=environ, **kwargs)
    return respuesta.get_data(as_text=True)


def decisiones(tmp_path):
    with open(tmp_path / "d.jsonl", encoding="utf-8") as f:
        return [json.loads(linea) for linea in f]


# === 1. Modo sombra / activo ===================================================================

def test_sin_variable_el_modo_es_sombra_y_nunca_desvia_pero_anota(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch)
    assert portero.politica.modo == SOMBRA

    assert visitar(portero, "198.51.100.66", "/.env") == "real"
    assert visitar(portero, "198.51.100.66", "/", query="q=' OR 1=1--") == "real"
    assert visitar(portero, "198.51.100.66", "/productos/1") == "real"   # "ya marcado": igual a la real
    assert visitar(portero, "198.51.100.10", "/", query="q=mate") == "real"
    assert tiendas["veces"]["copia"] == 0

    ataque, inyeccion, marcado, normal = decisiones(tmp_path)
    assert all(d["destino"] == REAL and d["modo"] == SOMBRA for d in (ataque, inyeccion, marcado, normal))
    assert ataque["motivo"] == "ataque" and ataque["destino_sombra"] == COPIA and "trampa" in ataque["seguras"]
    assert marcado["motivo"] == "ip_marcada" and marcado["destino_sombra"] == COPIA
    assert normal["motivo"] == "normal" and normal["destino_sombra"] == REAL
    assert "form" not in ataque   # en sombra va a la real: no se guarda su formulario


@pytest.mark.parametrize("valor", ["", "sombra", "SOMBRA", "activa", "si", "1"])
def test_cualquier_valor_que_no_sea_activo_es_sombra(tiendas, tmp_path, monkeypatch, valor):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo=valor)
    assert portero.politica.modo == SOMBRA
    assert visitar(portero, "198.51.100.66", "/.git/config") == "real"


def test_modo_activo_desvia(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    assert portero.politica.modo == ACTIVO
    assert visitar(portero, "198.51.100.66", "/.env") == "copia"
    assert visitar(portero, "198.51.100.66", "/productos/1") == "copia"
    assert visitar(portero, "198.51.100.10", "/productos/1") == "real"
    primera, segunda, otra = decisiones(tmp_path)
    assert primera["destino"] == COPIA and primera["modo"] == ACTIVO and "destino_sombra" not in primera
    assert segunda["motivo"] == "ip_marcada" and segunda["destino"] == COPIA
    assert otra["destino"] == REAL


# === 2. Marca por IP + navegador, con vencimiento ==============================================

@pytest.mark.parametrize("modo", ["activo", None])
def test_dos_navegadores_detras_de_la_misma_ip_no_se_mezclan(tiendas, tmp_path, monkeypatch, modo):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo=modo)
    esperado = "copia" if modo == "activo" else "real"

    # El atacante (Firefox) cae en una trampa desde el wifi de la sede.
    assert visitar(portero, IP_SEDE, "/.env", ua=FIREFOX) == esperado
    # El juez (Chrome), misma IP pública: sigue en la real, sin marca.
    assert visitar(portero, IP_SEDE, "/", ua=CHROME, query="q=mate") == "real"
    assert visitar(portero, IP_SEDE, "/productos/2", ua=CHROME) == "real"
    # El atacante sigue marcado.
    assert visitar(portero, IP_SEDE, "/productos/2", ua=FIREFOX) == esperado

    _trampa, juez1, juez2, atacante = decisiones(tmp_path)
    assert juez1["motivo"] == juez2["motivo"] == "normal"
    assert juez1.get("destino_sombra", REAL) == REAL and juez2.get("destino_sombra", REAL) == REAL
    assert atacante["motivo"] == "ip_marcada"
    assert portero.marcadas.marcado(IP_SEDE, FIREFOX) and not portero.marcadas.marcado(IP_SEDE, CHROME)
    assert [m["ip"] for m in portero.marcadas.lista()] == [IP_SEDE]
    assert portero.marcadas.lista()[0]["ua"] == FIREFOX


def test_la_ip_sola_nunca_queda_marcada(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    visitar(portero, IP_SEDE, "/.env", ua=FIREFOX)
    assert IP_SEDE not in portero.marcadas            # texto solo = IP + User-Agent vacío
    assert visitar(portero, IP_SEDE, "/", ua=None) == "real"   # sin User-Agent: otro visitante
    # Pero decidir() sigue funcionando con "marcadas" como antes (portero.py le pasa {ip} solo si IP+UA).
    assert decidir(IP_SEDE, "GET", "/", "", {}, "", b"", {IP_SEDE}, [])["destino"] == COPIA


def test_la_marca_vence_y_se_renueva_si_sigue_atacando(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo", PORTERO_MARCA_MINUTOS="30")
    reloj = [1_000_000.0]
    portero.marcadas.reloj = lambda: reloj[0]

    assert visitar(portero, "198.51.100.66", "/.env") == "copia"
    reloj[0] += 29 * 60
    assert visitar(portero, "198.51.100.66", "/") == "copia"       # todavía marcado
    reloj[0] += 2 * 60                                              # 31 minutos: venció
    assert visitar(portero, "198.51.100.66", "/") == "real"
    assert len(portero.marcadas) == 0

    # Vuelve a atacar: se marca de nuevo, y cada ataque nuevo renueva los 30 minutos.
    assert visitar(portero, "198.51.100.66", "/wp-login.php") == "copia"
    reloj[0] += 20 * 60
    assert visitar(portero, "198.51.100.66", "/", query="q=' OR 1=1--") == "copia"   # renueva
    reloj[0] += 20 * 60                                             # 40 desde la marca, 20 desde el último ataque
    assert visitar(portero, "198.51.100.66", "/") == "copia"
    reloj[0] += 11 * 60
    assert visitar(portero, "198.51.100.66", "/") == "real"


def test_minutos_por_defecto_y_por_variable(monkeypatch):
    monkeypatch.delenv("PORTERO_MARCA_MINUTOS", raising=False)
    assert Memoria(None).segundos == 30 * 60
    monkeypatch.setenv("PORTERO_MARCA_MINUTOS", "5")
    assert Memoria(None).segundos == 5 * 60
    for raro in ("mucho", "0", "-3", "nan"):
        monkeypatch.setenv("PORTERO_MARCA_MINUTOS", raro)
        assert Memoria(None).segundos == 30 * 60


def test_marcas_con_navegador_sobreviven_el_reinicio_y_las_vencidas_no(tmp_path):
    archivo = str(tmp_path / "marcadas.db")
    memoria = Memoria(archivo, minutos=30)
    memoria.marcar(IP_SEDE, FIREFOX, ["trampa"])
    memoria.marcar("198.51.100.7", CURL, "sqli")
    memoria.cerrar()

    otra = Memoria(archivo, minutos=30)
    assert otra.marcado(IP_SEDE, FIREFOX) and not otra.marcado(IP_SEDE, CHROME)
    assert ("198.51.100.7", CURL) in otra and len(otra) == 2
    assert [(m["ip"], m["ua"]) for m in leer_archivo(archivo)] == [(IP_SEDE, FIREFOX), ("198.51.100.7", CURL)]
    otra.cerrar()

    # Una hora después ya no queda ninguna: ni para el panel ni al reiniciar (y se borran del archivo).
    una_hora = time.time() + 3600
    assert leer_archivo(archivo, ahora=una_hora) == []
    tarde = Memoria(archivo, minutos=30, reloj=lambda: una_hora)
    assert len(tarde) == 0 and not tarde.marcado(IP_SEDE, FIREFOX)
    tarde.cerrar()
    with sqlite3.connect(archivo) as conexion:
        assert conexion.execute("SELECT COUNT(*) FROM marcas").fetchone()[0] == 0


def test_archivo_viejo_solo_por_ip_se_lee_pero_no_desvia(tmp_path, capsys):
    archivo = str(tmp_path / "marcadas.db")
    with sqlite3.connect(archivo) as conexion:   # formato anterior: tabla "marcadas", solo IP
        conexion.execute("CREATE TABLE marcadas (orden INTEGER PRIMARY KEY AUTOINCREMENT, ip TEXT NOT NULL UNIQUE,"
                         " hora TEXT NOT NULL, motivo TEXT NOT NULL DEFAULT '')")
        conexion.execute("INSERT INTO marcadas (ip, hora, motivo) VALUES (?, ?, ?)",
                         (IP_SEDE, "2026-12-12T10:00:00-03:00", "trampa"))
    # El panel lo sigue leyendo como antes.
    assert leer_archivo(archivo) == [{"ip": IP_SEDE, "ua": "", "hora": "2026-12-12T10:00:00-03:00",
                                      "motivo": "trampa"}]
    # El portero lo abre sin romperlo, avisa, y no desvía a nadie por esa IP sola.
    memoria = Memoria(archivo)
    assert "solo por IP" in capsys.readouterr().err
    assert not memoria.marcado(IP_SEDE, FIREFOX) and len(memoria) == 0
    memoria.marcar(IP_SEDE, FIREFOX, "trampa")
    memoria.cerrar()
    with sqlite3.connect(archivo) as conexion:
        assert conexion.execute("SELECT ip FROM marcadas").fetchall() == [(IP_SEDE,)]   # la vieja, intacta
    assert [(m["ip"], m["ua"]) for m in leer_archivo(archivo)] == [(IP_SEDE, FIREFOX)]


# === 3. Puntaje: solo anota, nunca desvía ======================================================

def test_herramienta_sin_cookies_a_ruta_interna_suma_pero_no_desvia(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    assert visitar(portero, "198.51.100.20", "/admin/", ua=CURL, extra={"HTTP_ACCEPT_LANGUAGE": ""}) == "real"
    d = decisiones(tmp_path)[-1]
    assert d["destino"] == REAL and d["motivo"] == "normal"
    assert set(d["senales"]) == {"herramienta_a_ruta_interna", "sin_cookies_a_ruta_interna"}
    assert d["puntos"] == 6 and d["sospecha"] == "sospechoso (6 puntos)"
    assert len(portero.marcadas) == 0   # el puntaje nunca marca


def test_navegador_sin_sec_fetch_ni_idioma_cuenta_como_herramienta(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    sin_nada = {k: "" for k in DE_NAVEGADOR}
    visitar(portero, "198.51.100.21", "/pedidos/7/pagar-simulado", metodo="POST", extra=sin_nada)
    assert "herramienta_a_ruta_interna" in decisiones(tmp_path)[-1]["senales"]
    # El mismo pedido desde un navegador de verdad (con cookie): nada.
    visitar(portero, "198.51.100.22", "/pedidos/7/pagar-simulado", metodo="POST",
            extra={"HTTP_COOKIE": "session=abc"})
    assert "puntos" not in decisiones(tmp_path)[-1]


def test_webhook_sin_firma_o_con_firma_invalida_suma(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    ip = "198.51.100.30"
    cuerpo = b'{"pedido_id": 1, "monto": 1, "estado": "aprobado"}'
    visitar(portero, ip, "/pedidos/webhook-pago", metodo="POST", data=cuerpo)
    visitar(portero, ip, "/pedidos/webhook-pago", metodo="POST", data=cuerpo, extra={"HTTP_X_FIRMA": "falsa"})
    visitar(portero, ip, "/pedidos/webhook-pago", metodo="POST", data=cuerpo, extra={"HTTP_X_FIRMA": "a" * 64})
    sin, mala, rechazada = decisiones(tmp_path)
    assert "webhook_sin_firma" in sin["senales"]
    assert "webhook_firma_invalida" in mala["senales"]
    assert "webhook_firma_invalida" in rechazada["senales"]   # la tienda la rechazó (400)
    assert rechazada["puntos"] == 9 and rechazada["sospecha"] == "sospechoso (9 puntos)"
    assert all(d["destino"] == REAL for d in (sin, mala, rechazada)) and tiendas["veces"]["copia"] == 0


def test_x_forwarded_for_del_cliente_suma(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    visitar(portero, "198.51.100.40", "/", extra={"HTTP_X_FORWARDED_FOR": "10.0.0.1"})
    d = decisiones(tmp_path)[-1]
    assert d["senales"] == ["xff_del_cliente"] and d["puntos"] == 2 and "sospecha" not in d
    assert d["destino"] == REAL


def test_enumeracion_e_ids_ajenos_suman_pero_no_desvian(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    ip = "198.51.100.50"
    for numero in range(101, 106):   # 5 pedidos ajenos seguidos (la tienda responde 404)
        assert visitar(portero, ip, f"/pedidos/{numero}") == "real"
    todas = decisiones(tmp_path)
    assert "ids_ajenos" in todas[2]["senales"]          # al tercer 403/404
    assert "enumeracion" in todas[4]["senales"]         # al quinto id distinto
    assert todas[-1]["puntos"] == 6 and todas[-1]["sospecha"] == "sospechoso (6 puntos)"
    assert all(d["destino"] == REAL and d["motivo"] == "normal" for d in todas)
    assert tiendas["veces"]["copia"] == 0 and len(portero.marcadas) == 0

    # Otro navegador de la misma IP no hereda esos puntos.
    visitar(portero, ip, "/pedidos/3", ua=CHROME)
    assert "puntos" not in decisiones(tmp_path)[-1]


def test_recorrer_productos_no_es_enumeracion(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    for numero in range(1, 13):
        visitar(portero, "198.51.100.60", f"/productos/{numero}")
    assert all("puntos" not in d for d in decisiones(tmp_path))


def test_puntaje_con_reloj_vence(tmp_path):
    memoria = Memoria(None, minutos=30)
    politica = Politica(memoria, modo=SOMBRA)
    reloj = [1000.0]
    politica.reloj = lambda: reloj[0]
    decision = {"seguras": [], "etiquetas": [], "motivo": "normal", "destino": REAL}
    entorno = {"HTTP_USER_AGENT": CURL}
    assert politica.puntuar("1.2.3.4", CURL, "GET", "/admin/", entorno, decision, 302)["puntos"] == 6
    reloj[0] += 31 * 60
    assert politica.puntuar("1.2.3.4", CURL, "GET", "/", entorno, decision, 200) == {}


# === 4. Id gigante en la ruta: desvío seguro =====================================================

@pytest.mark.parametrize("ruta", ["/productos/99999999999999999999", "/pedidos/12345678901",
                                  "/pedidos/1234567890/pagar"])
def test_id_gigante_desvia(ruta):
    d = decidir("203.0.113.66", "GET", ruta, "", {"user-agent": FIREFOX}, "", b"", set(), [])
    assert d["destino"] == COPIA and d["marcar"] and "id_gigante" in d["seguras"]


@pytest.mark.parametrize("ruta", ["/productos/123456789", "/pedidos/42", "/static/subidas/0123456789abcdef.jpg",
                                  "/?q=12345678901"])
def test_id_normal_no_desvia(ruta):
    d = decidir("203.0.113.10", "GET", ruta, "", {"user-agent": FIREFOX}, "", b"", set(), [])
    assert d["destino"] == REAL


# === 5. Navegador normal: compra completa, cero puntos y cero desvíos ============================

TOKEN_CSRF = re.compile(r'name="csrf" value="([^"]+)"')


@pytest.fixture
def tiendas_de_verdad(tmp_path, monkeypatch):
    from portero.datos_falsos import sembrar
    from tienda import create_app, seguridad

    seguridad._intentos.clear()
    sembrar(tmp_path / "copia.db")
    apps = {}
    for nombre in ("real", "copia"):
        monkeypatch.setenv("DATABASE", str(tmp_path / f"{nombre}.db"))
        monkeypatch.setenv("SECRET_KEY", f"clave-{nombre}-" + nombre[0] * 40)
        monkeypatch.setenv("REGISTRO_ARCHIVO", str(tmp_path / f"{nombre}.jsonl"))
        monkeypatch.setenv("PROXIES", "1")
        monkeypatch.setenv("PAGO_SIMULADO", "1")   # el cliente paga con la pasarela simulada
        apps[nombre] = create_app()
    servidores = {n: make_server("127.0.0.1", 0, a, threaded=True) for n, a in apps.items()}
    for servidor in servidores.values():
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield {"real": f"http://127.0.0.1:{servidores['real'].server_port}",
           "copia": f"http://127.0.0.1:{servidores['copia'].server_port}", "db_real": str(tmp_path / "real.db")}
    for servidor in servidores.values():
        servidor.shutdown()
        servidor.server_close()
    seguridad._intentos.clear()


@pytest.mark.parametrize("modo", ["activo", None])
def test_navegador_normal_compra_completa_sin_puntos_ni_desvio(tiendas_de_verdad, tmp_path, monkeypatch, modo):
    portero = nuevo_portero(tiendas_de_verdad, tmp_path, monkeypatch, modo=modo)
    c = Client(portero)
    c.environ_base = {"REMOTE_ADDR": IP_SEDE, "HTTP_USER_AGENT": CHROME, **DE_NAVEGADOR}

    def token(ruta):
        encontrado = TOKEN_CSRF.search(c.get(ruta, environ_base=c.environ_base).get_data(as_text=True))
        assert encontrado, ruta
        return encontrado.group(1)

    def post(ruta, datos, pagina):
        return c.post(ruta, data={**datos, "csrf": token(pagina)}, environ_base=c.environ_base)

    assert post("/registro", {"email": "juez@correo.test", "clave": "Clave'#segura2026",
                              "nombre": "María O'Connor"}, "/registro").status_code == 302
    c.get("/?q=mate", environ_base=c.environ_base)
    for producto in (1, 2, 3, 4, 5, 6):
        c.get(f"/productos/{producto}", environ_base=c.environ_base)
    assert post("/perfil/", {"nombre": "María O'Connor", "direccion": "Av. 18 de Julio 1234, apto 5 'B'"},
                "/perfil/").status_code == 302
    for producto in (2, 5):
        assert post("/carrito/agregar", {"producto_id": str(producto), "cantidad": "1"}, "/carrito/").status_code == 302
    assert post("/carrito/actualizar/2", {"cantidad": "2"}, "/carrito/").status_code == 302
    assert post("/carrito/cupon", {"codigo": "BIENVENIDA10"}, "/carrito/").status_code == 302
    r = post("/pedidos/checkout", {}, "/carrito/")
    assert r.status_code == 302 and "/pagar" in r.headers["Location"]
    pagar = "/" + r.headers["Location"].split("://", 1)[-1].split("/", 1)[-1]
    numero = re.search(r"/pedidos/(\d+)/pagar", pagar).group(1)
    assert post(f"/pedidos/{numero}/pagar-simulado", {}, pagar).status_code == 302
    assert c.get(f"/pedidos/{numero}", environ_base=c.environ_base).status_code == 200
    assert c.get("/pedidos/", environ_base=c.environ_base).status_code == 200
    with sqlite3.connect(tiendas_de_verdad["db_real"]) as conexion:
        assert conexion.execute("SELECT estado FROM pedidos").fetchall() == [("pagada",)]

    todas = decisiones(tmp_path)
    assert len(todas) > 20
    assert [d for d in todas if d["destino"] != REAL or d.get("destino_sombra", REAL) != REAL] == []
    assert [d for d in todas if "puntos" in d or "sospecha" in d] == []
    assert len(portero.marcadas) == 0


# === 6. Panel: modo y "hubiera desviado N" =====================================================

def test_panel_muestra_modo_sombra_y_cuanto_hubiera_desviado(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch)
    visitar(portero, "198.51.100.66", "/.env")
    visitar(portero, "198.51.100.66", "/productos/1")
    visitar(portero, "198.51.100.10", "/")
    visitar(portero, "198.51.100.20", "/admin/", ua=CURL)
    resumen = estado.Resumen()
    resumen.leer(str(tmp_path / "d.jsonl"))
    assert resumen.modo == SOMBRA and resumen.hubiera == 2 and len(resumen.sospechosos) == 1
    texto = estado.armar(resumen, portero.marcadas.lista(), "memoria", ancho=140)
    assert "Modo: SOMBRA" in texto and "hubiera desviado 2" in texto
    assert "Sospechosos por puntaje: 1" in texto and "sospechoso (6 puntos)" in texto
    assert "(sombra: COPIA)" in texto
    assert FIREFOX[:30] in texto   # la marca muestra el navegador


def test_panel_muestra_modo_activo(tiendas, tmp_path, monkeypatch):
    portero = nuevo_portero(tiendas, tmp_path, monkeypatch, modo="activo")
    visitar(portero, "198.51.100.66", "/.env")
    resumen = estado.Resumen()
    resumen.leer(str(tmp_path / "d.jsonl"))
    texto = estado.armar(resumen, [], "decisiones", ancho=120)
    assert "Modo: ACTIVO" in texto and "hubiera desviado" not in texto
