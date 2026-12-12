"""Pruebas de la memoria del portero (portero/memoria.py) y del panel (portero/estado.py).

Memoria: las IPs marcadas sobreviven a un reinicio, se guardan con motivo y hora, hay un
límite (se olvidan las más viejas), se puede escribir desde muchos threads a la vez y, si
el archivo falla, el portero sigue andando en RAM.

Panel: cuenta bien las visitas (real / copia), muestra IPs marcadas, top de ataques y las
últimas 10 decisiones, lee de a poco en --seguir y no deja que un atacante meta códigos
de control en la terminal.
"""

import json
import os
import stat
import threading
from datetime import datetime

import pytest
from werkzeug.serving import make_server
from werkzeug.test import Client

from portero import estado
from portero.memoria import Memoria, leer_archivo
from portero.portero import Portero

NAVEGADOR = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"


@pytest.fixture(autouse=True)
def modo_activo(monkeypatch):
    """Estas pruebas son del desvío de verdad: modo activo (el modo sombra está en test_portero_sombra.py)."""
    monkeypatch.setenv("PORTERO_MODO", "activo")


# --- Memoria ------------------------------------------------------------------------

def test_sin_archivo_funciona_como_un_set():
    memoria = Memoria(None)
    memoria.add("10.0.0.1", ["sqli"])
    memoria.add("10.0.0.1", ["xss"])   # repetida: no cambia nada
    assert "10.0.0.1" in memoria and "10.0.0.2" not in memoria
    assert len(memoria) == 1
    assert memoria.lista()[0]["motivo"] == "sqli"


def test_las_ips_sobreviven_un_reinicio_con_motivo_y_hora(tmp_path):
    archivo = str(tmp_path / "marcadas.db")
    memoria = Memoria(archivo)
    memoria.add("203.0.113.7", ["ruta_sensible", "trampa"])
    memoria.add("203.0.113.8", "sqli")
    memoria.cerrar()

    otra = Memoria(archivo)   # "reinicio"
    assert "203.0.113.7" in otra and "203.0.113.8" in otra and len(otra) == 2
    primera = otra.lista()[0]
    assert primera["ip"] == "203.0.113.7"
    assert primera["motivo"] == "ruta_sensible, trampa"
    datetime.fromisoformat(primera["hora"])   # hora válida
    # El panel lo lee sin abrirlo para escribir.
    assert [m["ip"] for m in leer_archivo(archivo)] == ["203.0.113.7", "203.0.113.8"]


def test_el_archivo_solo_lo_lee_el_dueno(tmp_path):
    archivo = tmp_path / "marcadas.db"
    Memoria(str(archivo)).add("203.0.113.7")
    assert stat.S_IMODE(os.stat(archivo).st_mode) == 0o600


def test_limite_olvida_las_mas_viejas_en_ram_y_en_el_archivo(tmp_path):
    archivo = str(tmp_path / "marcadas.db")
    memoria = Memoria(archivo, limite=3)
    for numero in range(1, 6):
        memoria.add(f"10.0.0.{numero}")
    assert [m["ip"] for m in memoria.lista()] == ["10.0.0.3", "10.0.0.4", "10.0.0.5"]
    assert "10.0.0.1" not in memoria
    assert [m["ip"] for m in leer_archivo(archivo)] == ["10.0.0.3", "10.0.0.4", "10.0.0.5"]

    # Con un límite más chico al reiniciar, se quedan las más nuevas.
    memoria.cerrar()
    chica = Memoria(archivo, limite=2)
    assert [m["ip"] for m in chica.lista()] == ["10.0.0.4", "10.0.0.5"]
    assert len(leer_archivo(archivo)) == 2


def test_limite_por_defecto_y_por_variable(monkeypatch):
    monkeypatch.delenv("PORTERO_MEMORIA_MAX", raising=False)
    assert Memoria(None).limite == 50_000
    monkeypatch.setenv("PORTERO_MEMORIA_MAX", "7")
    assert Memoria(None).limite == 7
    monkeypatch.setenv("PORTERO_MEMORIA_MAX", "muchas")
    assert Memoria(None).limite == 50_000


@pytest.mark.parametrize("limite, esperadas", [(10_000, 2000), (500, 500)])
def test_muchos_threads_a_la_vez(tmp_path, limite, esperadas):
    archivo = str(tmp_path / "marcadas.db")
    memoria = Memoria(archivo, limite=limite)
    errores = []

    def marcar(hilo):
        try:
            for numero in range(250):
                memoria.add(f"10.{hilo}.{numero // 256}.{numero % 256}", ["sqli"])
                assert f"10.{hilo}.0.0" in memoria or limite < 2000
        except Exception as error:   # noqa: BLE001 - se informa abajo
            errores.append(error)

    hilos = [threading.Thread(target=marcar, args=(h,)) for h in range(8)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    assert not errores
    assert len(memoria) == esperadas
    en_archivo = leer_archivo(archivo)
    assert len(en_archivo) == esperadas
    assert {m["ip"] for m in en_archivo} == {m["ip"] for m in memoria.lista()}


def test_archivo_roto_no_tira_el_portero_ni_lo_pisa(tmp_path, capsys):
    archivo = tmp_path / "marcadas.db"
    archivo.write_bytes(b"esto no es una base sqlite" * 100)
    memoria = Memoria(str(archivo))
    memoria.add("10.0.0.1")
    assert "10.0.0.1" in memoria                     # sigue andando en RAM
    assert "AVISO" in capsys.readouterr().err
    assert archivo.read_bytes().startswith(b"esto no es")   # no se tocó
    assert leer_archivo(str(archivo)) is None


def test_carpeta_inexistente_queda_en_ram(tmp_path, capsys):
    memoria = Memoria(str(tmp_path / "no" / "existe" / "marcadas.db"))
    memoria.add("10.0.0.1")
    assert "10.0.0.1" in memoria
    assert "AVISO" in capsys.readouterr().err


def test_ips_y_motivos_largos_se_recortan(tmp_path):
    memoria = Memoria(str(tmp_path / "m.db"))
    memoria.add("1" * 500, "x" * 5000)
    marca = memoria.lista()[0]
    assert len(marca["ip"]) == 45 and len(marca["motivo"]) == 200


# --- Portero + memoria: el atacante sigue marcado después de reiniciar --------------------

@pytest.fixture
def tiendas():
    """Dos tiendas mínimas que dicen quiénes son."""
    servidores = {}
    for nombre in ("real", "copia"):
        def app(environ, start_response, nombre=nombre):
            start_response("200 OK", [("Content-Type", "text/plain")])
            return [nombre.encode()]
        servidor = make_server("127.0.0.1", 0, app, threaded=True)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servidores[nombre] = servidor
    yield {n: f"http://127.0.0.1:{s.server_port}" for n, s in servidores.items()}
    for servidor in servidores.values():
        servidor.shutdown()
        servidor.server_close()


def visitar(portero, ip, ruta, query=""):
    respuesta = Client(portero).get(ruta, query_string=query,
                                    environ_base={"REMOTE_ADDR": ip, "HTTP_USER_AGENT": NAVEGADOR})
    return respuesta.get_data(as_text=True)


def test_ip_marcada_sigue_marcada_despues_de_reiniciar(tiendas, tmp_path, monkeypatch):
    monkeypatch.setenv("PORTERO_MEMORIA", str(tmp_path / "marcadas.db"))
    decisiones = str(tmp_path / "d.jsonl")

    primero = Portero(tiendas["real"], tiendas["copia"], archivo_decisiones=decisiones)
    assert visitar(primero, "198.51.100.66", "/.env") == "copia"
    assert visitar(primero, "198.51.100.10", "/", "q=mate") == "real"
    primero.marcadas.cerrar()

    reiniciado = Portero(tiendas["real"], tiendas["copia"], archivo_decisiones=decisiones)
    assert visitar(reiniciado, "198.51.100.66", "/productos/1") == "copia"
    assert visitar(reiniciado, "198.51.100.10", "/productos/1") == "real"
    ultima = json.loads(open(decisiones, encoding="utf-8").read().splitlines()[-2])
    assert ultima["ip"] == "198.51.100.66" and ultima["motivo"] == "ip_marcada"
    marca = leer_archivo(str(tmp_path / "marcadas.db"))[0]
    assert marca["ip"] == "198.51.100.66" and "trampa" in marca["motivo"]


def test_sin_variable_no_se_guarda_nada(tiendas, tmp_path, monkeypatch):
    monkeypatch.delenv("PORTERO_MEMORIA", raising=False)
    monkeypatch.chdir(tmp_path)
    portero = Portero(tiendas["real"], tiendas["copia"], archivo_decisiones=str(tmp_path / "d.jsonl"))
    assert visitar(portero, "198.51.100.66", "/.env") == "copia"
    assert portero.marcadas.archivo is None
    assert not list(tmp_path.glob("*.db"))


# --- Panel ------------------------------------------------------------------------------

def decision(ip, ruta, destino, motivo, seguras=(), etiquetas=None, hora="2026-12-12T14:03:21-03:00", **extra):
    return {"hora": hora, "ip": ip, "metodo": "GET", "ruta": ruta, "params": extra.pop("params", []),
            "etiquetas": list(etiquetas if etiquetas is not None else seguras), "seguras": list(seguras),
            "destino": destino, "motivo": motivo, "ua": "", "status": 200, **extra}


def escribir(archivo, entradas, modo="a"):
    with open(archivo, modo, encoding="utf-8") as salida:
        for entrada in entradas:
            salida.write(json.dumps(entrada, ensure_ascii=False) + "\n")


EJEMPLO = (
    [decision("127.0.0.1", "/", "real", "normal", params=[["q", "mate"]]) for _ in range(6)]
    + [
        decision("127.0.0.2", "/.env", "copia", "ataque", ["ruta_sensible", "trampa"]),
        decision("127.0.0.2", "/", "copia", "ip_marcada", ["sqli"], params=[["q", "' OR 1=1--"]]),
        decision("127.0.0.3", "/", "copia", "ataque", ["xss"], params=[["q", "<script>"]]),
        decision("127.0.0.6", "/pedidos/5", "real", "normal", [], ["idor"]),
        {"hora": "2026-12-12T14:05:00-03:00", "ip": "127.0.0.9", "metodo": "POST", "ruta": "/subir",
         "destino": "ninguno", "motivo": "cuerpo_muy_grande", "status": 413},
    ]
)


def test_resumen_cuenta_visitas_destinos_y_ataques(tmp_path):
    archivo = tmp_path / "d.jsonl"
    escribir(archivo, EJEMPLO)
    resumen = estado.Resumen()
    resumen.leer(str(archivo))
    assert resumen.total == 11
    assert resumen.destinos == {"real": 7, "copia": 3, "ninguno": 1}
    assert resumen.etiquetas["sqli"] == 1 and resumen.etiquetas["idor"] == 1
    assert list(resumen.marcadas) == ["127.0.0.2", "127.0.0.3"]
    assert resumen.marcadas["127.0.0.2"]["motivo"] == "ruta_sensible, trampa"
    assert len(resumen.ultimas) == 10 and resumen.ultimas[-1]["ip"] == "127.0.0.9"


def test_panel_muestra_todo_en_espanol(tmp_path):
    archivo = tmp_path / "d.jsonl"
    escribir(archivo, EJEMPLO)
    resumen = estado.Resumen()
    resumen.leer(str(archivo))
    marcadas, fuente = estado.marcadas_actuales(resumen, str(tmp_path / "no-hay.db"))
    assert fuente == "decisiones"
    texto = estado.armar(resumen, marcadas, fuente, ancho=120, color=False,
                         ahora=datetime(2026, 12, 12, 14, 10, 0))

    assert "Visitas totales:  11" in texto
    assert "a la tienda REAL" in texto and "a la tienda COPIA" in texto
    assert "64%" in texto and "27%" in texto            # 7/11 real, 3/11 copia
    assert "IPs MARCADAS: 2" in texto
    assert "127.0.0.2" in texto and "12/12 14:03:21" in texto
    assert "Búsqueda de archivos sensibles, Cayó en una ruta trampa" in texto
    assert "ATAQUES MÁS VISTOS" in texto and "Inyección SQL" in texto
    assert "solo se anota" in texto and "desvía a la copia" in texto
    assert "ÚLTIMAS 10 DECISIONES" in texto
    assert "ATAQUE" in texto and "ya marcada" in texto
    assert "/?q=' OR 1=1--" in texto
    assert "\x1b" not in texto                           # sin color: texto plano
    # La más nueva va arriba.
    ultimas = texto.split("ÚLTIMAS 10 DECISIONES")[1]
    assert ultimas.index("127.0.0.9") < ultimas.index("127.0.0.6")
    assert all(len(linea) <= 120 for linea in texto.splitlines())


def test_panel_usa_la_memoria_si_existe(tmp_path):
    memoria = Memoria(str(tmp_path / "m.db"))
    memoria.add("192.0.2.50", ["scanner"])
    resumen = estado.Resumen()
    marcadas, fuente = estado.marcadas_actuales(resumen, str(tmp_path / "m.db"))
    assert fuente == "memoria"
    texto = estado.armar(resumen, marcadas, fuente, ancho=100)
    assert "192.0.2.50" in texto and "Herramienta de ataque automática" in texto
    assert "sobreviven reinicios" in texto


def test_panel_no_deja_meter_codigos_de_control(tmp_path):
    """Un atacante pone ESC [2J (borrar pantalla) en la ruta o en la IP: se muestra escapado."""
    archivo = tmp_path / "d.jsonl"
    escribir(archivo, [decision("1.2.3.4\x1b[31m", "/\x1b[2J\x1b]0;hack\x07‮", "real", "normal",
                                params=[["q", "a\nb\rc"]])])
    resumen = estado.Resumen()
    resumen.leer(str(archivo))
    texto = estado.armar(resumen, [{"ip": "5.6.7.8\x1b[H", "hora": "x", "motivo": "\x1b[2J"}], "memoria",
                         ancho=200, color=False)
    assert "\x1b" not in texto and "\x07" not in texto and "‮" not in texto and "\r" not in texto
    assert "\\x1b[2J" in texto


def test_panel_lee_de_a_poco_y_aguanta_lineas_raras(tmp_path):
    archivo = tmp_path / "d.jsonl"
    escribir(archivo, EJEMPLO[:3])
    resumen = estado.Resumen()
    resumen.leer(str(archivo))
    assert resumen.total == 3

    # Llega más: una línea rota, una que no es objeto y una a medio escribir.
    with open(archivo, "a", encoding="utf-8") as salida:
        salida.write("{esto no es json\n[1, 2]\n")
        salida.write(json.dumps(EJEMPLO[6])[:20])
    resumen.leer(str(archivo))
    assert resumen.total == 3 and resumen.ilegibles == 2

    # Se termina de escribir la línea: ahora sí cuenta (y una sola vez).
    with open(archivo, "a", encoding="utf-8") as salida:
        salida.write(json.dumps(EJEMPLO[6])[20:] + "\n")
    resumen.leer(str(archivo))
    resumen.leer(str(archivo))
    assert resumen.total == 4 and resumen.destinos["copia"] == 1

    # Archivo rotado (más chico): se empieza de cero.
    escribir(archivo, EJEMPLO[:1], modo="w")
    resumen.leer(str(archivo))
    assert resumen.total == 1 and resumen.ilegibles == 0


def test_comando_sin_archivos_no_falla(tmp_path, capsys):
    assert estado.main(["--decisiones", str(tmp_path / "nada.jsonl"), "--memoria", str(tmp_path / "nada.db")]) == 0
    salida = capsys.readouterr().out
    assert "Visitas totales:  0" in salida and "Todavía no hay visitas" in salida
    assert not (tmp_path / "nada.db").exists()          # el panel nunca crea archivos


def test_comando_con_datos(tmp_path, capsys, monkeypatch):
    archivo = tmp_path / "d.jsonl"
    escribir(archivo, EJEMPLO)
    monkeypatch.setenv("PORTERO_DECISIONES", str(archivo))
    monkeypatch.setenv("PORTERO_MEMORIA", str(tmp_path / "nada.db"))
    assert estado.main([]) == 0
    salida = capsys.readouterr().out
    assert "Visitas totales:  11" in salida and "IPs MARCADAS: 2" in salida


def test_la_memoria_del_panel_no_modifica_el_archivo(tmp_path):
    archivo = tmp_path / "m.db"
    Memoria(str(archivo)).add("10.0.0.1")
    antes = archivo.read_bytes()
    assert leer_archivo(str(archivo))[0]["ip"] == "10.0.0.1"
    assert archivo.read_bytes() == antes
