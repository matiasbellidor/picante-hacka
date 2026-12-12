"""Pruebas del informe de ataques (portero/informe.py) con datos de ejemplo.

Las IPs son de los rangos de documentación (203.0.113.x, 198.51.100.x): no son de nadie.
"""

import json
import re

from portero import generar_pruebas, informe

ATACANTE = "203.0.113.7"
OTRO = "198.51.100.20"


def _jsonl(ruta, filas):
    ruta.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas), encoding="utf-8")
    return str(ruta)


def _decision(hora, ip, metodo, ruta, destino, etiquetas=(), params=(), form=None, ua="curl/8"):
    d = {"hora": f"2026-12-12T{hora}-03:00", "ip": ip, "metodo": metodo, "ruta": ruta,
         "params": [list(p) for p in params], "etiquetas": list(etiquetas),
         "seguras": [e for e in etiquetas if e in ("sqli", "xss", "trampa", "ruta_sensible", "scanner")],
         "destino": destino, "motivo": "ataque" if destino == "copia" else "normal", "ua": ua, "status": 200}
    if form is not None:
        d["form"] = [list(p) for p in form]
    return d


DECISIONES = [
    _decision("14:00:00", OTRO, "GET", "/", "real", params=[("q", "mate")]),                        # cliente normal
    _decision("14:01:00", ATACANTE, "GET", "/.env", "copia", ["ruta_sensible", "trampa"]),
    _decision("14:01:05", ATACANTE, "GET", "/", "copia", ["sqli"], params=[("q", "' OR 1=1--")]),
    _decision("14:01:06", ATACANTE, "GET", "/", "copia", ["sqli"], params=[("q", "' OR 1=1--")]),   # repetido
    _decision("14:01:10", ATACANTE, "GET", "/productos/1", "copia"),                                # navegación
    _decision("14:02:00", ATACANTE, "POST", "/perfil/", "copia", ["xss", "mass_assignment"],
              form=[("csrf", "***"), ("nombre", "<b>x</b> | `y`"), ("direccion", "Calle 1"), ("rol", "admin")]),
    _decision("14:03:00", OTRO, "GET", "/pedidos/5", "real", ["idor"]),                             # dudoso: a la real
    _decision("14:04:00", "2001:db8::1", "GET", "/", "copia", ["scanner"], params=[("id", "1")],
              ua="sqlmap/1.8 (https://sqlmap.org)"),
]
COPIA = [  # lo que anotó la tienda copia (el portero le pasa la IP en X-Forwarded-For)
    {"hora": "2026-12-12T14:01:05-03:00", "ip": ATACANTE, "metodo": "GET", "ruta": "/", "query": "q=' OR 1=1--",
     "status": 200, "etiquetas": [{"tipo": "sqli", "puntos": 5}]},
]


def _filas(texto):
    return [l for l in texto.splitlines() if re.match(r"\| \d+ \|", l)]


def _columnas(fila):
    # Separa por | sin contar los \| escapados.
    return [c.strip() for c in re.split(r"(?<!\\)\|", fila)[1:-1]]


def test_enmascarar_ip():
    assert informe.enmascarar("198.51.100.136") == "198.51.x.x"
    assert informe.enmascarar("198.51.100.136*") == "198.51.x.x*"
    assert informe.enmascarar("2001:db8::1") == "2001:db8:x:x"
    assert informe.enmascarar("<script>") == "?"
    assert informe.enmascarar(None) == "?"


def test_celda_no_rompe_la_tabla():
    texto = informe.celda("a|b`c\nd\x1b[31m", 100)
    assert "\n" not in texto and "`" not in texto and "\x1b" not in texto
    assert "a\\|b" in texto
    assert len(informe.celda("x" * 500, 60)) == 60


def test_informe_desde_el_portero(tmp_path):
    salida = tmp_path / "INFORME.md"
    pruebas = tmp_path / "pruebas.py"
    decisiones = _jsonl(tmp_path / "decisiones.jsonl", DECISIONES)
    copia = _jsonl(tmp_path / "copia.jsonl", COPIA)
    assert informe.main(["--decisiones", decisiones, "--copia", copia, "--salida", str(salida),
                         "--pruebas", str(pruebas), "--sin-correr"]) == 0
    texto = salida.read_text(encoding="utf-8")
    filas = _filas(texto)

    # 5 ataques únicos: .env, sqli (2 veces), perfil, idor (real), scanner. La navegación no cuenta.
    assert len(filas) == 5
    for fila in filas:
        assert len(_columnas(fila)) == 9, fila   # el | del atacante no rompe la tabla

    columnas = [_columnas(f) for f in filas]

    def fila_con(texto):
        return next(c for c in columnas if texto in c[3])

    env = fila_con("GET /.env")
    assert env[1] == "14:01:00" and env[2] == "203.0.x.x"
    assert env[4] == "A05 Security Misconfiguration"
    assert env[5] == "copia (trampa)"
    assert "tienda/registro.py:_trampa" in env[8] or "404" in env[8]

    sqli = fila_con("OR 1=1")
    assert sqli[1] == "14:01:05 (x2)"
    assert sqli[4] == "A03 Injection"
    assert "tienda/catalogo.py:inicio" in sqli[8]

    perfil = fila_con("POST /perfil/")
    assert perfil[4] == "A03 Injection, A08 Software and Data Integrity Failures"
    assert "tienda/perfil.py:ver" in perfil[8]

    idor = fila_con("GET /pedidos/5")
    assert idor[5] == "real" and idor[4] == "A01 Broken Access Control"
    assert "tienda/pedidos.py:pedido_propio" in idor[8]
    assert idor[2] == "198.51.x.x"

    scanner = fila_con("herramienta")
    assert "sqlmap" in scanner[3] and scanner[2] == "2001:db8:x:x"

    # Las IPs completas no aparecen en ningún lado.
    for ip in (ATACANTE, OTRO, "2001:db8::1"):
        assert ip not in texto

    # Los números de prueba de lo que fue a la copia coinciden con generar_pruebas.
    esperados = [generar_pruebas._id(n, a) for n, a in
                 enumerate(generar_pruebas.juntar_ataques(DECISIONES, COPIA), 1)]
    nombres = [c[6].strip("`") for c in columnas]
    for nombre in esperados:
        assert nombre in nombres
    assert len(esperados) == 4 and len(set(nombres)) == 5

    # Resumen: 5 ataques, 4 en la trampa, 5 pruebas, sin correr.
    assert "**5 ataques únicos**" in texto
    assert "**4 en la trampa**" in texto
    assert "**5 pruebas generadas**" in texto
    assert "no se corrieron" in texto
    assert all(c[7] == "sin correr" for c in columnas)

    # El archivo de pruebas es Python válido y tiene los 5 ataques.
    codigo = pruebas.read_text(encoding="utf-8")
    compile(codigo, str(pruebas), "exec")
    assert "Ataques únicos: 5" in codigo


def test_informe_desde_el_registro_de_la_tienda(tmp_path):
    """Sin portero: todo cayó en la real; detrás de un túnel la IP sale de X-Forwarded-For."""
    registro = _jsonl(tmp_path / "registro.jsonl", [
        {"hora": "2026-12-12T12:30:22-03:00", "ip": "127.0.0.1", "xff": "198.51.100.9, 10.0.0.1",
         "metodo": "GET", "ruta": "/.git/config", "query": "", "status": 404,
         "etiquetas": [{"tipo": "ruta_sensible", "puntos": 5}, {"tipo": "trampa", "puntos": 6}]},
        {"hora": "2026-12-12T12:31:00-03:00", "ip": "127.0.0.1", "xff": "198.51.100.9",
         "metodo": "GET", "ruta": "/", "query": "q=mate", "status": 200, "etiquetas": []},
        {"hora": "2026-12-12T12:32:00-03:00", "ip": "127.0.0.1", "xff": "198.51.100.9",
         "metodo": "POST", "ruta": "/login", "query": "", "cuerpo": "csrf=***&email=x@y.test&clave=***",
         "status": 200, "etiquetas": [{"tipo": "fuerza_bruta", "puntos": 3}]},
    ])
    salida = tmp_path / "INFORME.md"
    assert informe.main(["--registro", registro, "--salida", str(salida), "--sin-correr"]) == 0
    texto = salida.read_text(encoding="utf-8")
    filas = [_columnas(f) for f in _filas(texto)]
    assert len(filas) == 2
    assert all(f[2] == "198.51.x.x*" and f[5] == "real" for f in filas)
    assert filas[1][4] == "A07 Identification and Authentication Failures"
    assert "tienda/auth.py:login" in filas[1][8]
    assert "**0 en la trampa**" in texto
    assert "X-Forwarded-For" in texto
    assert "198.51.100.9" not in texto
    assert (tmp_path / "INFORME_ATAQUES_pruebas.py").exists()


def test_leer_resultados_y_fallas(tmp_path):
    xml = tmp_path / "r.xml"
    xml.write_text(
        '<testsuites><testsuite>'
        '<testcase name="test_ataque_grabado_contra_la_real[001-GET-/-sqli]"/>'
        '<testcase name="test_ataque_grabado_contra_la_real[002-GET-/x-xss]">'
        '<failure message="AssertionError: error 500 con GET /x&#10;más">x</failure></testcase>'
        '<testcase name="otra_cosa"/>'
        '</testsuite></testsuites>', encoding="utf-8")
    resultados = informe.leer_resultados(str(xml))
    assert resultados == {"001-GET-/-sqli": ("pasa", ""),
                          "002-GET-/x-xss": ("FALLA", "AssertionError: error 500 con GET /x")}

    eventos = informe.eventos_del_registro([
        {"hora": "2026-12-12T10:00:00", "ip": ATACANTE, "metodo": "GET", "ruta": "/", "query": "q=' or 1=1",
         "etiquetas": [{"tipo": "sqli"}]},
        {"hora": "2026-12-12T10:00:01", "ip": ATACANTE, "metodo": "GET", "ruta": "/x", "query": "q=<b>",
         "etiquetas": [{"tipo": "xss"}]},
    ])
    ataques = informe.armar_ataques(eventos, [])
    resultados = {ataques[0]["prueba"]: ("pasa", ""), ataques[1]["prueba"]: ("FALLA", "error 500 con GET /x")}
    texto = informe.armar_informe(ataques, resultados, "prueba", "/tmp/p.py", corrio=True)
    assert "**FALLA**" in texto
    assert "**1 fallas reales encontradas**" in texto
    assert "Fallas para arreglar" in texto and "error 500 con GET /x" in texto


def test_corre_las_pruebas_contra_la_real(tmp_path):
    """De punta a punta: genera las pruebas, las corre con pytest y anota el resultado."""
    registro = _jsonl(tmp_path / "registro.jsonl", [
        {"hora": "2026-12-12T12:42:48-03:00", "ip": ATACANTE, "metodo": "GET", "ruta": "/",
         "query": 'q="><script>alert(1)</script>', "status": 200, "etiquetas": [{"tipo": "xss", "puntos": 4}]},
        {"hora": "2026-12-12T12:43:00-03:00", "ip": ATACANTE, "metodo": "GET", "ruta": "/.env",
         "query": "", "status": 404, "etiquetas": [{"tipo": "trampa", "puntos": 6}]},
    ])
    salida = tmp_path / "INFORME.md"
    assert informe.main(["--registro", registro, "--salida", str(salida)]) == 0
    texto = salida.read_text(encoding="utf-8")
    filas = [_columnas(f) for f in _filas(texto)]
    assert [f[7] for f in filas] == ["pasa", "pasa"]
    assert "**2 pruebas generadas**" in texto
    assert "**0 fallas reales encontradas**" in texto
