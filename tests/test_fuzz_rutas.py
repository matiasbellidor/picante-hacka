"""Fuzzing de TODAS las rutas de la tienda (validación masiva).

Recorre app.url_map con el cliente de pruebas, como anónimo, cliente y admin, con
cada método (permitido o no) y con valores al azar (semilla fija) en cada campo de
formulario y de query: vacíos, enormes (100 KB), unicode raro, bytes nulos,
negativos, floats, notación científica, campos repetidos, JSON e inyecciones típicas.

Propiedades que se exigen en TODAS las respuestas:
- nunca un 500 (ni una excepción sin atrapar);
- nunca un traceback ni una ruta de archivo del servidor en el cuerpo;
- headers de seguridad presentes (también en los errores 400/403/404/405/413/429).

El tiempo total está acotado (PRESUPUESTO_SEGUNDOS) para que la suite siga siendo rápida.
"""

import io
import json
import random
import re
import time

from urllib.parse import urlencode

from werkzeug.datastructures import MultiDict

from tests.conftest import crear_admin, login, registrar

SEMILLA = 20261212
PRESUPUESTO_SEGUNDOS = 25
METODOS = ["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]

# Todos los campos que lee la tienda (formularios y query).
CAMPOS = [
    "email", "clave", "nombre", "direccion", "cantidad", "producto_id", "codigo", "texto",
    "descripcion", "precio", "stock", "q", "min", "max", "orden", "siguiente",
]

HEADERS_SEGURIDAD = ["Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy"]

# Señales de que se escapó un detalle interno.
FUGAS = re.compile(r"Traceback|File \"/|\.py\", line \d|werkzeug\.|sqlite3\.|jinja2\.exceptions", re.I)

VALORES_FIJOS = [
    "", " ", "0", "-1", "-999999999999", "1e9", "1E-5", "1.5", "-0.0", "NaN", "inf", "-inf",
    "99999999999999999999999", "0x10", "1_000", "١٢٣", "²", "½", "1,5", "1.000,50", "$ 100",
    "\x00", "a\x00b", "\r\n", "‮", "﻿", "퟿", "𝕏𝕪𝕫", "🧉" * 50, "ñ" * 300, "Ω≈ç√∫",
    "' OR 1=1 --", "\" or \"\"=\"", "1; DROP TABLE usuarios", "admin'--", "' UNION SELECT password_hash FROM usuarios --",
    "<script>alert(1)</script>", "\"><img src=x onerror=alert(1)>", "javascript:alert(1)", "{{7*7}}", "${7*7}",
    "../../../../etc/passwd", "..\\..\\windows\\win.ini", "%00", "%2e%2e%2f", "//evil.com", "https://evil.com",
    "http://169.254.169.254/latest/meta-data/", "; cat /etc/passwd", "$(id)", "`whoami`",
    '{"rol": "admin"}', "[1,2,3]", "null", "true", "precio", "nombre", "asc", "desc", "precio_desc",
]


def valor_al_azar(rnd):
    tirada = rnd.random()
    if tirada < 0.55:
        return rnd.choice(VALORES_FIJOS)
    if tirada < 0.65:
        return "A" * (100 * 1024)  # 100 KB
    if tirada < 0.80:
        return str(rnd.choice([rnd.randint(-10**12, 10**12), rnd.uniform(-1e6, 1e6), rnd.randint(0, 50)]))
    if tirada < 0.90:
        return "".join(chr(rnd.choice([rnd.randint(0, 0x7F), rnd.randint(0x80, 0xD7FF), rnd.randint(0xE000, 0x10FFFF)]))
                       for _ in range(rnd.randint(1, 40)))
    return f"{rnd.choice(VALORES_FIJOS)}{rnd.choice(VALORES_FIJOS)}"


def ruta_concreta(regla, rnd):
    """Reemplaza los <int:...> por números al azar (existentes, inexistentes y gigantes)."""
    def numero(_m):
        return str(rnd.choice([1, 2, 3, 0, 5, 999, 2**31, 2**63, 10**25]))
    ruta = re.sub(r"<int:[^>]+>", numero, regla)
    return re.sub(r"<path:[^>]+>", lambda _m: rnd.choice(["estilos.css", "../../tienda/db.py", "x%00.css", "nada"]), ruta)


def pares_al_azar(rnd):
    """Lista de (campo, valor) con algunos campos repetidos (arrays)."""
    pares = []
    for campo in rnd.sample(CAMPOS, rnd.randint(1, 6)):
        for _ in range(rnd.choice([1, 1, 1, 2, 3])):
            pares.append((campo, valor_al_azar(rnd)))
    return pares


def _sesion(cliente):
    cookie = cliente.get_cookie("session")
    return cookie.value if cookie else None


def _restaurar(cliente, sesion):
    """Cada petición sale con la sesión del rol (un logout o login al azar no la cambia)."""
    if sesion:
        cliente.set_cookie("session", sesion)
    else:
        cliente.delete_cookie("session")


def _csrf(app, sesion):
    if not sesion:
        return ""
    serializador = app.session_interface.get_signing_serializer(app)
    return serializador.loads(sesion).get("csrf", "")


def test_fuzz_todas_las_rutas(app, tmp_path):
    app.config["CARPETA_SUBIDAS"] = str(tmp_path / "subidas")
    rnd = random.Random(SEMILLA)

    # Roles: anónimo, cliente y admin (cada uno con su sesión fija).
    anonimo = app.test_client()
    anonimo.get("/login")  # sesión con token CSRF
    cliente = app.test_client()
    registrar(cliente, "fuzz@prueba.test")
    admin = app.test_client()
    email, clave = crear_admin(app)
    login(admin, email, clave)
    roles = []
    for nombre, c in (("anonimo", anonimo), ("cliente", cliente), ("admin", admin)):
        sesion = _sesion(c)
        roles.append((nombre, c, sesion, _csrf(app, sesion)))
    assert roles[1][3] and roles[2][3], "no se pudo armar la sesión de cliente/admin"

    reglas = [r.rule for r in app.url_map.iter_rules()] + ["/no-existe", "/.env", "/productos/abc"]
    problemas = []
    combinaciones = 0
    inicio = time.monotonic()

    def probar(rol, c, metodo, ruta, **kwargs):
        nonlocal combinaciones
        combinaciones += 1
        try:
            respuesta = c.open(ruta, method=metodo, **kwargs)
        except AssertionError as error:  # oráculo de fuga del conftest
            problemas.append(f"{rol} {metodo} {ruta}: {error}")
            return
        except Exception as error:  # excepción sin atrapar = 500
            problemas.append(f"{rol} {metodo} {ruta}: 500 {type(error).__name__}: {error!s:.120}")
            return
        if respuesta.status_code >= 500:
            problemas.append(f"{rol} {metodo} {ruta}: {respuesta.status_code}")
        faltan = [h for h in HEADERS_SEGURIDAD if h not in respuesta.headers]
        if faltan:
            problemas.append(f"{rol} {metodo} {ruta} ({respuesta.status_code}): faltan headers {faltan}")
        cuerpo = respuesta.get_data(as_text=True)
        if FUGAS.search(cuerpo) or app.root_path in cuerpo:
            problemas.append(f"{rol} {metodo} {ruta}: fuga de detalle interno")

    vuelta = 0
    while time.monotonic() - inicio < PRESUPUESTO_SEGUNDOS and vuelta < 12:
        vuelta += 1
        for regla in reglas:
            for rol, c, sesion, csrf in roles:
                for metodo in METODOS:
                    if time.monotonic() - inicio > PRESUPUESTO_SEGUNDOS:
                        break
                    _restaurar(c, sesion)
                    ruta = ruta_concreta(regla, rnd)
                    query = pares_al_azar(rnd) if rnd.random() < 0.6 else []
                    extra = {"query_string": urlencode(query)} if query else {}
                    tipo = rnd.random()
                    if metodo in ("GET", "HEAD", "OPTIONS", "DELETE"):
                        probar(rol, c, metodo, ruta, **extra)
                    elif tipo < 0.15:
                        # JSON (la tienda no lo usa: tiene que responder 4xx, no 500)
                        cuerpo = json.dumps(dict(pares_al_azar(rnd)) | {"csrf": csrf})
                        probar(rol, c, metodo, ruta, data=cuerpo, content_type="application/json", **extra)
                    elif tipo < 0.25:
                        # Multipart con un archivo "imagen" basura
                        datos = dict(pares_al_azar(rnd))
                        datos["csrf"] = csrf
                        datos["imagen"] = (io.BytesIO(rnd.randbytes(rnd.randint(0, 2048))),
                                           rnd.choice(["x.png", "x.jpg", "x.webp", "x.php", "../x.png", "", "x.png\x00.php"]))
                        probar(rol, c, metodo, ruta, data=datos, content_type="multipart/form-data", **extra)
                    else:
                        pares = pares_al_azar(rnd)
                        if rnd.random() < 0.85:
                            pares.append(("csrf", csrf))
                        probar(rol, c, metodo, ruta, data=MultiDict(pares), **extra)

    duracion = time.monotonic() - inicio
    print(f"\nfuzz rutas: {combinaciones} combinaciones en {duracion:.1f} s, {len(problemas)} problemas")
    # El presupuesto de tiempo es fijo, así que en una máquina lenta o cargada se
    # prueban menos combinaciones sin que eso sea un problema real (ya pasó: 590
    # combinaciones en Windows). Exigir un mínimo alto convertía la lentitud en un
    # falso rojo. Este mínimo es solo un sanity-check de que el fuzzer corrió de
    # verdad (0 o pocas combinaciones sí sería sospechoso); el hallazgo real de
    # seguridad sigue siendo `problemas`, que no se toca.
    assert combinaciones >= 20, f"el fuzzer casi no corrió ({combinaciones} combinaciones)"
    assert not problemas, "\n".join(problemas[:30])
