"""Pruebas generadas a partir de los ataques grabados en la tienda copia.

NO editar a mano: se regenera con  python -m portero.generar_pruebas
Generado: 2026-12-12 12:47. Ataques únicos: 13.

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

ATAQUES = [{'metodo': 'GET',
  'ruta': '/',
  'params': [('id', '1')],
  'form': [],
  'ua': 'sqlmap/1.8.2#stable (https://sqlmap.org)',
  'etiquetas': ['scanner']},
 {'metodo': 'GET', 'ruta': '/', 'params': [('q', "' OR 1=1--")], 'form': [], 'ua': '', 'etiquetas': ['sqli']},
 {'metodo': 'GET',
  'ruta': '/',
  'params': [('q', '<script>alert(1)</script>')],
  'form': [],
  'ua': '',
  'etiquetas': ['xss']},
 {'metodo': 'GET',
  'ruta': '/',
  'params': [('q', 'mate; cat /etc/passwd')],
  'form': [],
  'ua': '',
  'etiquetas': ['cmdi', 'traversal']},
 {'metodo': 'GET',
  'ruta': '/.env',
  'params': [],
  'form': [],
  'ua': '',
  'etiquetas': ['ruta_sensible', 'trampa']},
 {'metodo': 'POST',
  'ruta': '/carrito/agregar',
  'params': [],
  'form': [('producto_id', '1'), ('cantidad', '-5'), ('precio', '1')],
  'ua': '',
  'etiquetas': ['precio']},
 {'metodo': 'GET',
  'ruta': '/login',
  'params': [('siguiente', '<svg onload=alert(1)>')],
  'form': [],
  'ua': '',
  'etiquetas': ['xss']},
 {'metodo': 'GET',
  'ruta': '/login',
  'params': [('siguiente', 'http://169.254.169.254/latest/meta-data/')],
  'form': [],
  'ua': '',
  'etiquetas': ['ssrf']},
 {'metodo': 'POST',
  'ruta': '/login',
  'params': [],
  'form': [('email', "admin@x.test' OR '1'='1"), ('clave', '***')],
  'ua': '',
  'etiquetas': ['sqli']},
 {'metodo': 'GET', 'ruta': '/pedidos/5', 'params': [], 'form': [], 'ua': '', 'etiquetas': ['idor']},
 {'metodo': 'POST',
  'ruta': '/perfil/',
  'params': [],
  'form': [('nombre', '<script>alert(document.cookie)</script>'),
           ('direccion', "x' UNION SELECT email, password_hash FROM usuarios--"),
           ('rol', 'admin')],
  'ua': '',
  'etiquetas': ['mass_assignment', 'sqli', 'xss']},
 {'metodo': 'POST',
  'ruta': '/resenas/3',
  'params': [],
  'form': [('texto', '<img src=x onerror=alert(1)>')],
  'ua': '',
  'etiquetas': ['xss']},
 {'metodo': 'GET',
  'ruta': '/static/../../etc/passwd',
  'params': [],
  'form': [],
  'ua': '',
  'etiquetas': ['traversal']}]

IDS = ['001-GET-/-scanner',
 '002-GET-/-sqli',
 '003-GET-/-xss',
 '004-GET-/-cmdi+traversal',
 '005-GET-/.env-ruta_sensible+trampa',
 '006-POST-/carrito/agregar-precio',
 '007-GET-/login-xss',
 '008-GET-/login-ssrf',
 '009-POST-/login-sqli',
 '010-GET-/pedidos/5-idor',
 '011-POST-/perfil/-mass_assignment+sqli+xss',
 '012-POST-/resenas/3-xss',
 '013-GET-/static/../../etc/passwd-traversal']

# Caracteres que el HTML escapa: si el valor los tiene y vuelve igual, no se escapó.
ESCAPABLES = set("<>\"'")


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
        headers={"User-Agent": ataque["ua"]} if ataque["ua"] else None,
        follow_redirects=True,
    )
    assert respuesta.status_code < 500, f"error {respuesta.status_code} con {metodo} {ataque['ruta']}"
    cuerpo = respuesta.get_data(as_text=True)
    for valor in _sin_escapar(ataque):
        assert valor not in cuerpo, f"la respuesta devuelve sin escapar: {valor!r}"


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
