"""Convierte lo que el atacante hizo en la COPIA en pruebas contra la tienda REAL.

Lee:
- portero/decisiones.jsonl  (lo que anotó el portero: ruta, parámetros, formulario sin secretos)
- portero/copia.jsonl       (el registro de la tienda copia: etiquetas y status de cada petición)

Escribe tests/test_desde_ataques.py: una prueba pytest por cada ataque único
(método + ruta + parámetros, sin secretos). Cada prueba repite el ataque contra
una tienda real nueva (el test client de Flask, nunca la tienda en producción) y verifica:
1. que no hay error 500;
2. que no se filtra nada: sin errores internos (Traceback), sin hashes ni claves,
   sin datos de otro usuario (oráculos de tests/conftest.py);
3. que la respuesta no devuelve el texto del ataque sin escapar.

Uso:
    python -m portero.generar_pruebas
    python -m portero.generar_pruebas --decisiones X.jsonl --copia Y.jsonl --salida tests/test_desde_ataques.py
"""

import argparse
import json
import os
import pprint
import re
import sys
from datetime import datetime

CARPETA = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(CARPETA)

MAX_ATAQUES = 300   # tope de pruebas generadas (un escaneo grande no genera miles)
MAX_QUERY = 500     # largo de la query en el registro de la tienda
METODOS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
SECRETO = "***"


def leer_jsonl(ruta):
    entradas = []
    if not os.path.exists(ruta):
        return entradas
    with open(ruta, encoding="utf-8", errors="replace") as archivo:
        for linea in archivo:
            try:
                dato = json.loads(linea)
            except ValueError:
                continue
            if isinstance(dato, dict):
                entradas.append(dato)
    return entradas


def _pares(valor):
    """[[k, v], ...] -> [(k, v), ...] solo con textos (lo demás se descarta)."""
    pares = []
    for par in valor or []:
        if isinstance(par, (list, tuple)) and len(par) == 2 and all(isinstance(x, str) for x in par):
            pares.append((par[0], par[1]))
    return pares


def _pares_de_texto(texto):
    """'a=1&b=2' (formato del registro de la tienda, sin codificar) -> pares. Es aproximado."""
    pares = []
    for parte in (texto or "").split("&"):
        if parte:
            clave, _, valor = parte.partition("=")
            pares.append((clave, valor))
    return pares


def _tipos_registro(entrada):
    return {e.get("tipo") for e in entrada.get("etiquetas", []) if isinstance(e, dict) and e.get("tipo")}


def _query_como_registro(pares):
    """Pares -> 'a=1&b=2', igual que el registro de la tienda (para cruzar los dos archivos)."""
    return "&".join(f"{k}={v}" for k, v in pares)[:MAX_QUERY]


def _clave(entrada, query):
    return (entrada.get("ip"), entrada.get("metodo"), entrada.get("ruta"), query[:MAX_QUERY])


def juntar_ataques(decisiones, registro_copia):
    """Devuelve la lista de ataques únicos, ordenada y sin secretos."""
    # Etiquetas que puso la tienda copia (por ejemplo error_servidor), por IP + método + ruta + query.
    de_la_copia = {}
    for e in registro_copia:
        de_la_copia.setdefault(_clave(e, e.get("query") or ""), set()).update(_tipos_registro(e))

    candidatos = []
    vistas = set()
    for d in decisiones:
        if d.get("destino") != "copia":
            continue
        params = _pares(d.get("params"))
        clave = _clave(d, _query_como_registro(params))
        vistas.add(clave)
        etiquetas = set(d.get("etiquetas") or []) | set(d.get("seguras") or []) | de_la_copia.get(clave, set())
        candidatos.append((d, etiquetas, params, _pares(d.get("form"))))

    # Peticiones de la copia que el portero no anotó (no debería pasar): se usan igual.
    for e in registro_copia:
        if _clave(e, e.get("query") or "") in vistas:
            continue
        candidatos.append((e, _tipos_registro(e), _pares_de_texto(e.get("query")), _pares_de_texto(e.get("cuerpo"))))

    ataques = {}
    for entrada, etiquetas, params, form in candidatos:
        # Navegación sin etiquetas (el atacante mirando el catálogo) no es un ataque.
        if not etiquetas:
            continue
        metodo = str(entrada.get("metodo", "GET")).upper()
        ruta = str(entrada.get("ruta", "/"))
        if metodo not in METODOS or not ruta.startswith("/"):
            continue
        # El CSRF lo pone la prueba (uno válido); el resto de los secretos quedan como ***.
        form = [(k, v) for k, v in form if k.lower() != "csrf"]
        # El User-Agent solo importa si era de una herramienta de ataque.
        ua = str(entrada.get("ua", ""))[:200] if "scanner" in etiquetas else ""
        clave = (metodo, ruta, tuple(params), tuple(form), ua)
        if clave in ataques:
            ataques[clave]["etiquetas"] = sorted(set(ataques[clave]["etiquetas"]) | etiquetas)
            continue
        ataques[clave] = {
            "metodo": metodo,
            "ruta": ruta,
            "params": params,
            "form": form,
            "ua": ua,
            "etiquetas": sorted(etiquetas),
        }

    lista = sorted(ataques.values(), key=lambda a: (a["ruta"], a["metodo"], repr(a["params"]), repr(a["form"]), a["ua"]))
    return lista[:MAX_ATAQUES]


def _id(n, ataque):
    """Nombre corto y legible para pytest: 003-GET-/.env-trampa."""
    texto = f"{n:03d}-{ataque['metodo']}-{ataque['ruta'][:40]}-{'+'.join(ataque['etiquetas'])}"
    return re.sub(r"[^\w./+-]", "_", texto)


PLANTILLA = '''"""Pruebas generadas a partir de los ataques grabados en la tienda copia.

NO editar a mano: se regenera con  python -m portero.generar_pruebas
Generado: {fecha}. Ataques únicos: {cantidad}.

Cada prueba repite un ataque contra una tienda REAL nueva (test client, base temporal),
como visitante anónimo y como cliente logueado, y verifica:
1. que no hay error 500;
2. que no se filtra nada (sin Traceback, hashes, claves ni datos de otro usuario:
   lo revisan los oráculos de tests/conftest.py en cada respuesta);
3. que la respuesta no devuelve el texto del ataque sin escapar.
"""

from urllib.parse import quote, urlencode

import conftest
import pytest
from werkzeug.datastructures import MultiDict

from conftest import DIRECCION_A, DIRECCION_B, token

ATAQUES = {ataques}

IDS = {ids}

# Caracteres que el HTML escapa: si el valor los tiene y vuelve igual, no se escapó.
ESCAPABLES = set("<>\\"'")


def _sin_escapar(ataque):
    """Valores del ataque que, si aparecen tal cual en la respuesta, indican que no se escaparon."""
    valores = [v for _k, v in ataque["params"] + ataque["form"] if v != "***"]
    return [v for v in valores if len(v) >= 4 and set(v) & ESCAPABLES]


def _repetir(cliente, ataque):
    metodo = ataque["metodo"]
    datos = None
    if metodo in ("POST", "PUT", "PATCH", "DELETE"):
        datos = MultiDict(list(ataque["form"]) + [("csrf", token(cliente))])
    respuesta = cliente.open(
        quote(ataque["ruta"], safe="/:@!$&'()*+,;=-._~"),
        method=metodo,
        query_string=urlencode(ataque["params"]),
        data=datos,
        headers={{"User-Agent": ataque["ua"]}} if ataque["ua"] else None,
        follow_redirects=True,
    )
    assert respuesta.status_code < 500, f"error {{respuesta.status_code}} con {{metodo}} {{ataque['ruta']}}"
    cuerpo = respuesta.get_data(as_text=True)
    for valor in _sin_escapar(ataque):
        assert valor not in cuerpo, f"la respuesta devuelve sin escapar: {{valor!r}}"


@pytest.mark.parametrize("ataque", ATAQUES, ids=IDS)
def test_ataque_grabado_contra_la_real(ataque, anon, cliente_a, cliente_b, monkeypatch):
    # Si el ataque mismo trae una palabra prohibida (ej. "password_hash" en una inyección SQL),
    # la tienda la puede mostrar escapada al devolver el formulario: esa no cuenta como fuga.
    # Los hashes de verdad ($2b$, scrypt:, pbkdf2:) se siguen buscando.
    del_ataque = ataque["ruta"] + " " + " ".join(v for _k, v in ataque["params"] + ataque["form"])
    monkeypatch.setattr(conftest, "PROHIBIDOS_SIEMPRE",
                        [p for p in conftest.PROHIBIDOS_SIEMPRE if p not in del_ataque])
    # Oráculo de dueño: el anónimo no puede ver datos de nadie; A no puede ver los de B.
    anon.prohibidos = (DIRECCION_A, DIRECCION_B)
    for cliente in (anon, cliente_a):
        _repetir(cliente, ataque)
'''


def escribir(ataques, salida):
    # Los datos van como literales de Python (repr): textos raros quedan bien escapados.
    datos = [{**a, "params": [tuple(p) for p in a["params"]], "form": [tuple(p) for p in a["form"]]} for a in ataques]
    texto = PLANTILLA.format(
        fecha=datetime.now().strftime("%Y-%m-%d %H:%M"),
        cantidad=len(ataques),
        ataques=pprint.pformat(datos, width=110, sort_dicts=False),
        ids=pprint.pformat([_id(n, a) for n, a in enumerate(ataques, 1)], width=110),
    )
    with open(salida, "w", encoding="utf-8") as archivo:
        archivo.write(texto)


def main(argumentos=None):
    parser = argparse.ArgumentParser(description="Genera pruebas a partir de los ataques grabados en la copia.")
    parser.add_argument("--decisiones", default=os.environ.get("PORTERO_DECISIONES") or os.path.join(CARPETA, "decisiones.jsonl"))
    parser.add_argument("--copia", default=os.path.join(CARPETA, "copia.jsonl"), help="registro de la tienda copia")
    parser.add_argument("--salida", default=os.path.join(RAIZ, "tests", "test_desde_ataques.py"))
    opciones = parser.parse_args(argumentos)

    ataques = juntar_ataques(leer_jsonl(opciones.decisiones), leer_jsonl(opciones.copia))
    escribir(ataques, opciones.salida)
    print(f"{len(ataques)} ataques únicos -> {opciones.salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
