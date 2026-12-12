"""Prueba rápida de las reglas: ataques que deben marcarse y pedidos normales que no.

Uso:  python3 probar_reglas.py
"""

import base64
import json
import sys

from reglas import Comportamiento, analizar_peticion, analizar_respuesta

fallos = 0


def tipos(hallazgos):
    return sorted({h["tipo"] for h in hallazgos})


def chequear(nombre, obtenido, esperado):
    global fallos
    ok = obtenido == esperado
    fallos += not ok
    extra = "" if ok else f"(esperado {esperado})"
    print("OK   " if ok else "FALLA", nombre, "->", obtenido, extra)


P = analizar_peticion

# --- Ataques que deben marcarse
chequear("sqli en búsqueda", tipos(P("GET", "/buscar", "q=%27%20OR%201%3D1--", {}, b"")), ["sqli"])
chequear("xss en búsqueda", tipos(P("GET", "/buscar", "q=<script>alert(1)</script>", {}, b"")), ["xss"])
chequear("traversal", tipos(P("GET", "/archivo", "f=../../etc/passwd", {}, b"")), ["traversal"])
chequear("comando", tipos(P("GET", "/ping", "host=1.1.1.1;cat /etc/passwd", {}, b"")), ["cmdi", "traversal"])
chequear(".env", tipos(P("GET", "/.env", "", {}, b"")), ["ruta_sensible"])
chequear("sqlmap", tipos(P("GET", "/", "", {"user-agent": "sqlmap/1.8"}, b"")), ["scanner"])
chequear("cantidad negativa", tipos(P("POST", "/carrito", "", {}, b'{"producto":3,"cantidad":-2}')), ["precio"])
chequear("precio desde el navegador", tipos(P("POST", "/checkout", "", {}, b'{"producto":3,"precio":1}')), ["precio"])
chequear("role=admin", tipos(P("POST", "/perfil", "", {}, b"direccion=x&role=admin")), ["mass_assignment"])
cabecera = base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode()).decode().rstrip("=")
chequear("jwt alg none", tipos(P("GET", "/pedidos", "", {"authorization": f"Bearer {cabecera}.e30."}, b"")), ["jwt_none"])

# --- Pedidos normales que NO deben marcarse
chequear("normal: producto", tipos(P("GET", "/productos/3", "", {}, b"")), [])
chequear("normal: O'Brien", tipos(P("GET", "/buscar", "q=O%27Brien", {}, b"")), [])
chequear("normal: filtros &id= &cat=", tipos(P("GET", "/buscar", "q=jugo&id=5&cat=bebidas", {}, b"")), [])
chequear("normal: admin legítimo", tipos(P("GET", "/admin/productos", "", {}, b"")), [])
chequear("normal: campo control=", tipos(P("POST", "/perfil", "", {}, b"direccion=Av+1&control=si")), [])
chequear("normal: carrito", tipos(P("POST", "/carrito", "", {}, b'{"producto":3,"cantidad":2}')), [])
chequear("normal: reseña con apóstrofo", tipos(P("POST", "/resenas", "", {}, "texto=It's great, 10/10".encode())), [])

# --- Respuestas de la tienda
R = analizar_respuesta
chequear("resp: error sql", tipos(R("", 500, "text/html", b"sqlite3.OperationalError: near")), ["fuga_error_sql"])
chequear("resp: hash", tipos(R("", 200, "application/json", b'{"email":"a@b.c","password_hash":"$2b$12$abcdefghij"}')), ["fuga_secreto"])
chequear(
    "resp: xss reflejado",
    tipos(R("/buscar?q=<script>alert(1)</script>", 200, "text/html", b"<p>Resultados para <script>alert(1)</script></p>")),
    ["xss_reflejado"],
)
chequear("resp: normal", tipos(R("/buscar?q=jugo", 200, "text/html", b"<p>Resultados para jugo</p>")), [])

# --- Comportamiento (varias peticiones de la misma IP)
c, h = Comportamiento(), []
for _ in range(5):
    h += c.analizar("1.1.1.1", "POST", "/login", 401)
chequear("fuerza bruta", tipos(h), ["fuerza_bruta"])

c, h = Comportamiento(), []
for i in range(1, 6):
    h += c.analizar("2.2.2.2", "GET", f"/pedidos/{i}", 200)
chequear("idor", tipos(h), ["idor"])

c, h = Comportamiento(), []
for i in range(3):
    h += c.analizar("3.3.3.3", "GET", f"/productos/{i}", 200)
chequear("normal: 3 productos", tipos(h), [])

print("\nFALLOS:", fallos)
sys.exit(1 if fallos else 0)
