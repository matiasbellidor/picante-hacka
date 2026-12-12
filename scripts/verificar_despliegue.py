#!/usr/bin/env python3
"""Verifica que la tienda publicada corra la versión arreglada (y no una vieja).

Uso:
    python3 scripts/verificar_despliegue.py http://127.0.0.1:8000

Por qué existe: el informe de Faraday mostró que los arreglos estaban en main pero
la tienda online seguía con una versión vieja ("deployment drift"). Este script
revisa desde afuera, en segundos, que lo publicado tenga los arreglos.

Es seguro correrlo contra producción: SOLO hace pedidos GET. No crea cuentas,
no crea pedidos y no manda formularios. (Las rutas trampa /.env y /.git/config
quedan anotadas en el registro de ataques: es esperable.)

Sale con código 0 si todo está bien y 1 si algún chequeo falla.
Solo usa la biblioteca estándar de Python.
"""

import sys
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

TIEMPO_MAXIMO = 10  # segundos por pedido
AGENTE = "verificar-despliegue/1.0"

# Si alguno de estos textos aparece, /.env o /.git/config devolvieron el archivo de verdad.
SEÑALES_DE_ARCHIVO = ("SECRET_KEY", "PAGO_SECRETO", "[core]", "repositoryformatversion", "[remote")


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    """Queremos ver el código real (302, 404...), no seguir la redirección."""

    def redirect_request(self, *args, **kwargs):
        return None


_abridor = urllib.request.build_opener(_SinRedirecciones)


def pedir(base, ruta):
    """GET a base+ruta. Devuelve (código, headers, cuerpo). Código None si no hubo respuesta."""
    pedido = urllib.request.Request(urljoin(base, ruta), method="GET", headers={"User-Agent": AGENTE})
    try:
        with _abridor.open(pedido, timeout=TIEMPO_MAXIMO) as respuesta:
            return respuesta.status, respuesta.headers, respuesta.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read(200_000).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as error:
        return None, None, str(error)


def verificar(base):
    """Corre todos los chequeos. Devuelve una lista de (descripción, ok, detalle)."""
    base = base.rstrip("/") + "/"
    es_https = urlsplit(base).scheme == "https"
    resultados = []

    def anotar(descripcion, ok, detalle=""):
        resultados.append((descripcion, bool(ok), detalle))

    # 0. La tienda responde.
    codigo, headers, cuerpo = pedir(base, "/")
    anotar("La tienda responde en /", codigo == 200, f"código {codigo}" if codigo else cuerpo)
    if codigo is None:
        return resultados  # sin conexión no tiene sentido seguir

    # 1. Id gigante: la versión vieja daba 500 (error interno), la arreglada da 404.
    codigo_id, _, _ = pedir(base, "/productos/99999999999999999999")
    anotar("/productos/99999999999999999999 da 404 (no 500)", codigo_id == 404, f"código {codigo_id}")

    # 2. Headers de seguridad.
    necesarios = ["Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Permissions-Policy"]
    if es_https:
        necesarios.append("Strict-Transport-Security")
    for nombre in necesarios:
        valor = headers.get(nombre)
        anotar(f"Header {nombre} presente", bool(valor), valor or "falta")
    if not es_https:
        anotar("Strict-Transport-Security (solo se exige con https)", True, "no aplica: la URL es http")

    # 3. Cookie de sesión protegida. /login pone el token CSRF en la sesión, así que manda la cookie.
    _, headers_login, _ = pedir(base, "/login")
    cookies = headers_login.get_all("Set-Cookie") if headers_login else None
    sesion = next((c for c in cookies or [] if c.lower().startswith("session=")), None)
    if sesion is None:
        anotar("Cookie de sesión con HttpOnly y SameSite", False, "/login no mandó la cookie 'session'")
    else:
        atributos = {a.strip().split("=")[0].lower() for a in sesion.split(";")[1:]}
        anotar("Cookie de sesión con HttpOnly", "httponly" in atributos)
        anotar("Cookie de sesión con SameSite", "samesite" in atributos)
        if es_https:
            anotar("Cookie de sesión con Secure (https)", "secure" in atributos)

    # 4. Pago simulado sin login: nunca puede dar 200.
    codigo_pago, _, _ = pedir(base, "/pedidos/1/pagar-simulado")
    anotar("GET /pedidos/1/pagar-simulado sin login no da 200", codigo_pago not in (200, None), f"código {codigo_pago}")

    # 5. Archivos secretos que nunca se sirven.
    for ruta in ("/.env", "/.git/config"):
        codigo_archivo, _, cuerpo_archivo = pedir(base, ruta)
        fuga = any(s in cuerpo_archivo for s in SEÑALES_DE_ARCHIVO)
        anotar(f"{ruta} no devuelve contenido", codigo_archivo != 200 and not fuga, f"código {codigo_archivo}")

    return resultados


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or not argv[0].startswith(("http://", "https://")):
        print("Uso: python3 scripts/verificar_despliegue.py http(s)://host[:puerto]", file=sys.stderr)
        return 2

    print(f"Verificando la tienda en {argv[0]}\n")
    resultados = verificar(argv[0])
    for descripcion, ok, detalle in resultados:
        marca = "✅" if ok else "❌"
        print(f"{marca} {descripcion}" + (f"  ({detalle})" if detalle else ""))

    fallas = sum(1 for _, ok, _ in resultados if not ok)
    print()
    if fallas:
        print(f"❌ FALLARON {fallas} de {len(resultados)} chequeos: la tienda publicada NO tiene la versión arreglada.")
        return 1
    print(f"✅ Los {len(resultados)} chequeos pasaron: la tienda publicada tiene la versión arreglada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
