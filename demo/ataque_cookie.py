#!/usr/bin/env python3
"""Ataque de demo: ¿la cookie de sesión copiada sigue sirviendo después del logout?

Uso:  python3 demo/ataque_cookie.py http://127.0.0.1:18902

Pasos:
  1. Registra un usuario al azar.
  2. Cierra esa sesión y vuelve a entrar con login (como un usuario normal).
  3. Guarda una copia de la cookie "session" (esto es lo que se "roba").
  4. El usuario hace logout.
  5. Con la cookie vieja pide /perfil/.
     - Si muestra el perfil: VULNERABLE.
     - Si manda al login:    PROTEGIDO.

Solo usa la librería estándar de Python (urllib). Usar SOLO contra tu propia tienda.
"""

import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

RE_CSRF = re.compile(r'name="csrf" value="([^"]+)"')


class SinRedirecciones(urllib.request.HTTPRedirectHandler):
    """No seguir redirecciones: queremos ver el 302 tal cual."""

    def redirect_request(self, *args, **kwargs):
        return None


ABRIDOR = urllib.request.build_opener(SinRedirecciones)


class Navegador:
    """Un navegador mínimo: guarda las cookies a mano para poder copiarlas."""

    def __init__(self, base):
        self.base = base.rstrip("/")
        self.cookies = {}

    def pedir(self, metodo, ruta, datos=None, cookies=None):
        cookies = self.cookies if cookies is None else cookies
        cuerpo = urllib.parse.urlencode(datos).encode() if datos is not None else None
        pedido = urllib.request.Request(self.base + ruta, data=cuerpo, method=metodo)
        if cookies:
            pedido.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()))
        try:
            resp = ABRIDOR.open(pedido, timeout=10)
        except urllib.error.HTTPError as e:  # 302, 400, 429...: igual queremos leerla
            resp = e
        texto = resp.read().decode("utf-8", "replace")
        # Guardar las cookies nuevas (solo si es "nuestro" navegador).
        if cookies is self.cookies:
            for linea in resp.headers.get_all("Set-Cookie") or []:
                nombre, _, resto = linea.partition("=")
                valor = resto.split(";", 1)[0]
                if valor and "Expires=Thu, 01 Jan 1970" not in linea:
                    self.cookies[nombre.strip()] = valor
                else:
                    self.cookies.pop(nombre.strip(), None)
        return resp.status, resp.headers.get("Location", ""), texto

    def csrf(self, ruta):
        _, _, texto = self.pedir("GET", ruta)
        encontrado = RE_CSRF.search(texto)
        if not encontrado:
            sys.exit(f"No encontré el token csrf en {ruta}")
        return encontrado.group(1)


def paso(texto):
    print(f"  -> {texto}")


def main():
    if len(sys.argv) != 2:
        sys.exit("Uso: python3 ataque_cookie.py URL_BASE   (ej: http://127.0.0.1:18902)")
    base = sys.argv[1]
    nav = Navegador(base)
    email = f"victima-{secrets.token_hex(4)}@demo.test"
    clave = "clave-" + secrets.token_hex(6)

    print(f"\nAtacando {base}")

    # 1. Registro (la tienda deja la sesión abierta al registrarse).
    estado, _, _ = nav.pedir("POST", "/registro", {
        "csrf": nav.csrf("/registro"), "nombre": "Víctima", "email": email, "clave": clave,
    })
    if estado != 302:
        sys.exit(f"Falló el registro (HTTP {estado})")
    paso(f"Usuario registrado: {email}")

    # 2. Salir y volver a entrar con login, como haría cualquier usuario.
    nav.pedir("POST", "/logout", {"csrf": nav.csrf("/")})
    estado, _, _ = nav.pedir("POST", "/login", {
        "csrf": nav.csrf("/login"), "email": email, "clave": clave,
    })
    if estado != 302 or "session" not in nav.cookies:
        sys.exit(f"Falló el login (HTTP {estado})")
    paso("Login correcto")

    # 3. Copiar la cookie de sesión (lo que robaría un atacante).
    cookie_robada = {"session": nav.cookies["session"]}
    paso(f"Cookie copiada: session={cookie_robada['session'][:25]}...")
    estado, _, texto = nav.pedir("GET", "/perfil/", cookies=cookie_robada)
    if estado != 200 or email not in texto:
        sys.exit("La cookie copiada no funcionó ni siquiera antes del logout")
    paso("Con la copia se ve el perfil (normal: todavía no cerró sesión)")

    # 4. La víctima cierra sesión.
    nav.pedir("POST", "/logout", {"csrf": nav.csrf("/")})
    paso("La víctima hizo LOGOUT")

    # 5. El atacante reusa la cookie vieja.
    estado, destino, texto = nav.pedir("GET", "/perfil/", cookies=cookie_robada)
    paso(f"GET /perfil/ con la cookie vieja -> HTTP {estado} {destino}")

    raya = "=" * 60
    if estado == 200 and email in texto:
        print(f"\n{raya}\n  VULNERABLE: entré con la cookie vieja\n  (se ve el perfil de {email})\n{raya}\n")
        return 1
    print(f"\n{raya}\n  PROTEGIDO: la cookie vieja ya no sirve\n  (me manda al login)\n{raya}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
