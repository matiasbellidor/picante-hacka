"""Pruebas del comando `flask --app tienda ataques --resumen` (y `--desde`).

Se arma un registro de ejemplo en tmp_path y se corre el comando con el CliRunner de Flask.
"""

import json

import pytest


def _p(hora, ip, ruta, status=200, etiquetas=(), metodo="GET"):
    """Una línea del registro como la escribe la tienda."""
    etiquetas = [{"tipo": t, "puntos": 5} for t in etiquetas]
    return {
        "hora": f"2026-12-12T{hora}-03:00",
        "ip": ip,
        "usuario_id": None,
        "metodo": metodo,
        "ruta": ruta,
        "query": "",
        "status": status,
        "ms": 1.0,
        "ua": "prueba",
        "etiquetas": etiquetas,
        "puntos": sum(e["puntos"] for e in etiquetas),
    }


EJEMPLO = [
    _p("13:30:00", "10.0.0.9", "/"),                                     # usuario normal, antes del ataque
    _p("13:45:00", "10.0.0.7", "/.env", 404, ["trampa"]),                # ataque viejo, antes de las 14
    _p("14:01:05", "10.0.0.1", "/login", 200, ["sqli"], "POST"),
    _p("14:02:00", "10.0.0.1", "/login", 200, ["sqli", "scanner"], "POST"),
    _p("14:03:00", "10.0.0.1", "/", 200, ["xss"]),
    _p("14:10:00", "10.0.0.2", "/pedidos/5", 404, ["idor"]),
    _p("14:20:00", "10.0.0.9", "/productos/1"),                          # normal
    _p("15:00:00", "10.0.0.2", "/carrito/agregar", 500, ["error_servidor"], "POST"),
    _p("16:59:59", "10.0.0.1", "/carrito/agregar", 500, ["precio", "error_servidor"], "POST"),
]


@pytest.fixture
def registro(tmp_path):
    archivo = tmp_path / "registro.jsonl"
    lineas = [json.dumps(e, ensure_ascii=False) for e in EJEMPLO]
    lineas.insert(3, "esto no es json")  # una línea rota no tiene que romper el comando
    archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return archivo


def _correr(app, *args):
    resultado = app.test_cli_runner().invoke(args=["ataques", *args])
    assert resultado.exit_code == 0, resultado.output
    return resultado.output


def test_resumen_totales_y_horas(app, registro):
    salida = _correr(app, "--archivo", str(registro), "--resumen")
    assert "RESUMEN DE ATAQUES" in salida
    assert "Peticiones totales ..................... " in salida
    assert "      9" in salida.split("Peticiones totales")[1].splitlines()[0]
    con_etiqueta = salida.split("Con etiqueta de ataque")[1].splitlines()[0]
    assert "7" in con_etiqueta and "77.8 %" in con_etiqueta
    assert "Primer ataque .......................... 2026-12-12 13:45:00" in salida
    assert "Último ataque .......................... 2026-12-12 16:59:59" in salida


def test_resumen_conteo_por_etiqueta(app, registro):
    salida = _correr(app, "--archivo", str(registro), "--resumen")
    bloque = salida.split("Ataques por etiqueta")[1].split("Top 10 IPs")[0]
    filas = {fila.split()[1]: int(fila.split()[0]) for fila in bloque.splitlines() if fila.split()[:1] and fila.split()[0].isdigit()}
    assert filas == {"sqli": 2, "error_servidor": 2, "scanner": 1, "xss": 1, "idor": 1, "precio": 1, "trampa": 1}
    assert "CRÍTICA" in bloque  # la gravedad sale del catálogo del Vigía


def test_resumen_top_ips_y_rutas(app, registro):
    salida = _correr(app, "--archivo", str(registro), "--resumen")
    ips = salida.split("Top 10 IPs atacantes")[1].split("Top 10 rutas")[0].splitlines()
    primera_ip = next(f for f in ips if f.strip().startswith("1 "))
    assert "10.0.0.1" in primera_ip and "sqli x2" in primera_ip
    assert "10.0.0.9" not in salida.split("Top 10 IPs atacantes")[1].split("Top 10 rutas")[0]  # nunca atacó

    rutas = salida.split("Top 10 rutas atacadas")[1].split("Errores 500")[0].splitlines()
    primera_ruta = next(f for f in rutas if f.strip().startswith("1 "))
    assert "/carrito/agregar" in primera_ruta or "/login" in primera_ruta
    assert "/productos/1" not in "\n".join(rutas)


def test_resumen_lista_los_500(app, registro):
    salida = _correr(app, "--archivo", str(registro), "--resumen")
    bloque = salida.split("Errores 500 (error_servidor): 2")[1]
    fila = next(f for f in bloque.splitlines() if "/carrito/agregar" in f)
    assert fila.split()[0] == "2" and "POST" in fila and "2026-12-12 16:59:59" in fila


def test_resumen_desde_hora(app, registro):
    salida = _correr(app, "--archivo", str(registro), "--resumen", "--desde", "14:00")
    assert "Filtro:    solo peticiones desde 2026-12-12 14:00" in salida
    assert "      7" in salida.split("Peticiones totales")[1].splitlines()[0]
    assert "Primer ataque .......................... 2026-12-12 14:01:05" in salida
    assert "trampa" not in salida and "10.0.0.7" not in salida


def test_desde_invalido_da_error(app, registro):
    resultado = app.test_cli_runner().invoke(args=["ataques", "--archivo", str(registro), "--desde", "mañana"])
    assert resultado.exit_code != 0
    assert "--desde" in resultado.output


def test_resumen_sin_ataques_y_sin_archivo(app, tmp_path):
    limpio = tmp_path / "limpio.jsonl"
    limpio.write_text(json.dumps(_p("10:00:00", "10.0.0.9", "/")) + "\n", encoding="utf-8")
    salida = _correr(app, "--archivo", str(limpio), "--resumen")
    assert "(no hubo ataques)" in salida and "Errores 500 (error_servidor): 0" in salida

    salida = _correr(app, "--archivo", str(tmp_path / "no-existe.jsonl"), "--resumen")
    assert "No hay peticiones registradas" in salida


def test_modos_viejos_siguen_andando(app, registro):
    salida = _correr(app, "--archivo", str(registro))
    assert "== IPs sospechosas (por puntos) ==" in salida and "== Ataques por tipo ==" in salida
    salida = _correr(app, "--archivo", str(registro), "--ip", "10.0.0.2")
    assert "Peticiones de 10.0.0.2: 2" in salida


def test_detras_del_tunel_usa_x_forwarded_for(app, tmp_path):
    """En producción (túnel sin PROXIES) todo llega como 127.0.0.1: se agrupa por X-Forwarded-For."""
    archivo = tmp_path / "tunel.jsonl"
    lineas = []
    for ip_real, etiqueta in [("181.0.0.1", "sqli"), ("181.0.0.1", "sqli"), ("200.0.0.2", "xss")]:
        entrada = _p("14:00:00", "127.0.0.1", "/login", 200, [etiqueta])
        entrada["xff"] = f"{ip_real}, 10.0.0.1"
        lineas.append(json.dumps(entrada))
    archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")

    salida = _correr(app, "--archivo", str(archivo), "--resumen")
    ips = salida.split("Top 10 IPs atacantes")[1].split("Top 10 rutas")[0]
    assert "181.0.0.1*" in ips and "200.0.0.2*" in ips and "127.0.0.1" not in ips
    assert "X-Forwarded-For" in salida

    salida = _correr(app, "--archivo", str(archivo), "--ip", "181.0.0.1")
    assert "Peticiones de 181.0.0.1: 2" in salida
