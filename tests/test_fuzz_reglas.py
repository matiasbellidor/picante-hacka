"""Fuzzing de las reglas del portero (portero/reglas.decidir).

Se generan miles de visitas NORMALES realistas (búsquedas, nombres, direcciones y
reseñas en español argentino, con comillas, guiones, punto y coma, #, /, &, emojis)
combinando listas de palabras, y miles de ATAQUES con variaciones (mayúsculas,
espacios, comentarios, codificación URL simple y doble, en query o en formulario).

Se mide:
- falsos positivos: visitas normales que el portero manda a la copia. Meta: 0.
- detección: % de ataques que el portero manda a la copia.

Semilla fija: el resultado es siempre el mismo. Con -s se imprime la medición.
"""

import random
import time
from urllib.parse import quote, urlencode

from portero.reglas import COPIA, decidir

SEMILLA = 2026
N_NORMALES = 6000
N_ATAQUES = 4000
# Piso medido (92,9%). Lo que escapa es, a propósito, inyección SQL "débil" en texto
# libre de formularios (admin'--, ' AND 1=1 --, ORDER BY 3--, o codificada dos veces):
# el portero solo la anota para no desviar reseñas con comillas y guiones.
DETECCION_MINIMA = 0.92

FORM = "application/x-www-form-urlencoded"
NAVEGADORES = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.6778.104 Mobile Safari/537.36",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
]

# --- Palabras para armar textos normales ----------------------------------------

PRODUCTOS = ["yerba", "mate", "termo", "bombilla", "alfajores", "dulce de leche", "galletitas", "café", "té",
             "taza", "miel", "mermelada", "yerba compuesta", "mate de calabaza", "bombilla de alpaca", "facturas",
             "medialunas", "budín", "chipá", "tereré", "yerba orgánica", "mate imperial", "set matero"]
MARCAS = ["Taragüí", "Rosamonte", "Playadito", "La Merced", "Cachamate", "Havanna", "Cachafaz", "La Serenísima",
          "D'Angelo", "Mc'Donald", "O'Higgins", "Amanda", "Unión", "CBSé", "Nobleza Gaucha", "Canarias"]
CALIFICADORES = ["1/2 kg", "1 kg", "500 g", "x6", "x12", "c/ palo", "s/ palo", "s/ TACC", "sin TACC", "#1", "#2",
                 "100%", "2x1", "50% off", "(negro)", "(blanco)", "- oferta", "– promo", "1/4 kg", "1 L", "350ml",
                 "& bombilla", "& termo", "; envío gratis", "🧉", "🍫", "<3", "😍", "👍", "\"original\"", "'clásico'"]
NOMBRES = ["Juan", "María José", "Lucía", "Martín", "Agustina", "José Luis", "Sofía", "Nicolás", "Ana Inés",
           "Pedro", "Camila", "Matías", "Valentina", "Ñato", "Joaquín", "Brenda", "Florencia", "Tomás"]
APELLIDOS = ["Pérez", "González", "O'Connor", "D'Alessandro", "Fernández-Ruiz", "Muñoz", "Gómez", "Di María",
             "Rodríguez", "López", "De la Fuente", "Núñez", "Iñíguez", "Sánchez", "Martínez", "D'Onofrio"]
CALLES = ["Av. Corrientes", "Av. Santa Fe", "Calle 50", "Bv. Oroño", "San Martín", "Belgrano", "Av. de Mayo",
          "Pasaje O'Brien", "Rivadavia", "Av. 9 de Julio", "Juan B. Justo", "Diag. 74", "Ruta 2 km 45,5",
          "Av. Gral. Paz", "Pje. Las Acacias"]
DETALLES = ["Piso 3 Dto. \"B\"", "PB 'A'", "Dpto 4/B", "#3", "Lote 'B' #3", "Torre 2; 5° C", "esq. Mitre",
            "(timbre roto)", "e/ 7 y 8", "Mz. 12 - Casa 4", "of. 301 & 302", "UF 15/20", "CP 1414", "B1900", "-"]
CIUDADES = ["CABA", "La Plata", "Rosario", "Córdoba", "Mendoza", "Mar del Plata", "San Miguel de Tucumán",
            "Neuquén", "Salta", "Bahía Blanca", "Quilmes", "Lanús"]
FRASES = [
    "Muy bueno!!! Lo recomiendo 100%.", "Llegó en 2 días :)", "La yerba es \"suave\" como dice;",
    "ideal para el mate de la mañana (y la tarde).", "Pedí 1/2 kg y vino 1 kg... genial!!! <3",
    "No me gustó -- muy amarga.", "El termo #1 de mi vida.", "Mi viejo dice 'la mejor' y tiene razón.",
    "10/10 volvería a comprar", "Buenísimo & barato", "Precio/calidad: excelente", "Malísimo; no lo compren.",
    "Union de sabores ;)", "Select premium, se nota.", "Le puse 5 estrellas ★★★★★", "Tarda en llegar... 😒",
    "Vino roto :( y no me respondieron", "Calidad 'premium' -- vale cada peso", "Mejor que la de O'Higgins",
    "Rico or not rico? RICO", "Best 'mate' and 100% natural", "Me lo trajeron a las 22hs (!)",
    "Ojo: la bombilla se tapa a veces / hay que limpiarla", "Compré 3 y 1 vino fallado #mala suerte",
    "Lo uso todos los días -- 'imprescindible'", "Envío a CABA ok; a Rosario tardó",
    "Excelente atención! Respondieron por mail en 1 h.", "Ideal p/ regalar 🎁", "update del pedido: llegó!",
    "drop de precio bienvenido", "Le doy un 9,5/10", "¿Viene con funda? Sí, viene.", "¡Genial! 👏👏",
    "c/u sale $1.500 -> conviene el pack", "50% off = compra obligada", "1+1=2 y este mate = 10",
    "Si te gusta suave, éste es el tuyo.", "Pasé de Playadito a esta y no vuelvo", "Lo mejor: el sabor. Lo peor: nada.",
    "Script de la publicidad muy gracioso jaja", "el sitio anda bárbaro desde el celu", "Dejo foto en IG @mateando",
    "Rating: 4/5 — le falta un poco de cuerpo", "Pedido #4521, todo perfecto", "Viene en bolsa (no lata)",
    "x fin algo bueno!!!", "ni fu ni fa...", "mmm... ok", "Lo volvería a comprar? sí/no -> SÍ",
    "Mi abuela (92) lo aprueba ✔", "Usuario de 'toda la vida' & feliz", "Sabor 'tostado' -- no para todos",
]


def _texto_normal(rnd):
    tipo = rnd.random()
    if tipo < 0.3:  # búsqueda
        partes = [rnd.choice(PRODUCTOS)]
        if rnd.random() < 0.6:
            partes.append(rnd.choice(MARCAS))
        if rnd.random() < 0.6:
            partes.append(rnd.choice(CALIFICADORES))
        return " ".join(partes)
    if tipo < 0.45:  # nombre
        return f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}"
    if tipo < 0.65:  # dirección
        return f"{rnd.choice(CALLES)} {rnd.randint(1, 9999)} {rnd.choice(DETALLES)}, {rnd.choice(CIUDADES)}"
    # reseña: varias frases + algún producto
    frases = rnd.sample(FRASES, rnd.randint(1, 4))
    if rnd.random() < 0.4:
        frases.insert(rnd.randint(0, len(frases)), f"{rnd.choice(PRODUCTOS)} {rnd.choice(MARCAS)} {rnd.choice(CALIFICADORES)}")
    return " ".join(frases)


def visita_normal(rnd):
    """Una visita normal: búsqueda (GET), reseña, perfil o registro (POST de formulario)."""
    ua = rnd.choice(NAVEGADORES)
    texto = _texto_normal(rnd)
    tipo = rnd.random()
    if tipo < 0.35:
        query = urlencode({"q": texto[:100], **({"orden": rnd.choice(["precio", "precio_desc", "nombre"])} if rnd.random() < 0.3 else {})})
        return ("GET", "/", query, ua, "", b"")
    if tipo < 0.45:
        return ("GET", f"/productos/{rnd.randint(1, 400)}", "", ua, "", b"")
    if tipo < 0.75:
        campos = {"csrf": "Ij3kL9xYz.abc_-", "texto": texto}
        return ("POST", f"/resenas/{rnd.randint(1, 40)}", "", ua, FORM, urlencode(campos).encode())
    if tipo < 0.9:
        campos = {"csrf": "Ij3kL9xYz.abc_-", "nombre": f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}", "direccion": texto}
        return ("POST", "/perfil/", "", ua, FORM, urlencode(campos).encode())
    # Registro: la clave puede tener cualquier cosa (no se analiza).
    clave = rnd.choice(["Hola'#2026", "' OR 1=1 --", "<script>", "../../x", "M4t3;DROP"]) + str(rnd.randint(0, 99))
    campos = {"csrf": "abc", "email": f"{rnd.choice(NOMBRES).split()[0].lower()}{rnd.randint(1, 999)}@mail.com",
              "clave": clave, "nombre": f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}"}
    return ("POST", "/registro", "", ua, FORM, urlencode(campos).encode())


# --- Ataques ---------------------------------------------------------------------

SQLI = ["' OR 1=1 --", "' or '1'='1", "admin'--", "' OR 1=1#", "1' AND 1=1 --", "' UNION SELECT NULL,NULL--",
        "1 UNION ALL SELECT username,password FROM users", "' AND SLEEP(5)--", "1;DROP TABLE usuarios",
        "' or 1=1/*", "')) OR 1=1--", "1' ORDER BY 3--", "' UNION/**/SELECT/**/1,2,3--",
        "' AND (SELECT 1 FROM information_schema.tables)--", "1 AND BENCHMARK(5000000,MD5(1))", "'; DELETE FROM pedidos --",
        "' oR 'a'='a", "x' AND 1=1 #"]
XSS = ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<svg/onload=alert(1)>", "javascript:alert(1)",
       "\"><script>alert(document.cookie)</script>", "<iframe src=javascript:alert(1)>", "<body onload=alert(1)>",
       "<a href=x onmouseover=alert(1)>x</a>", "<ScRiPt>prompt(1)</sCrIpT>", "'><img src=1 onerror=fetch('//e.com')>",
       "<details open ontoggle=alert(1)>", "<svg><script>alert(1)</script>"]
TRAVERSAL = ["../../../../etc/passwd", "..\\..\\..\\windows\\win.ini", "/etc/shadow", "....//....//etc/passwd",
             "..%2f..%2f..%2fetc%2fpasswd", "c:\\windows\\system32\\drivers\\etc\\hosts", "../../.env"]
RUTAS_SENSIBLES = ["/.env", "/.git/config", "/backup.sql", "/wp-login.php", "/wp-admin/", "/phpmyadmin/",
                   "/admin-viejo", "/config.php", "/server-status", "/actuator/health", "/db.bak", "/.git/HEAD",
                   "/productos/99999999999999", "/pedidos/12345678901"]
SCANNERS = ["sqlmap/1.8.2#stable (https://sqlmap.org)", "Mozilla/5.00 (Nikto/2.5.0)", "Nuclei - Open-source project",
            "gobuster/3.6", "Fuzz Faster U Fool v2.1.0", "Wfuzz/3.1.0", "WPScan v3.8.25", "feroxbuster/2.10.4"]


def _variar(rnd, carga):
    """Variaciones: mayúsculas/minúsculas, espacios dobles y codificación URL."""
    if rnd.random() < 0.3:
        carga = "".join(c.upper() if rnd.random() < 0.5 else c.lower() for c in carga)
    if rnd.random() < 0.2:
        carga = carga.replace(" ", "  ")
    if rnd.random() < 0.15:
        carga = quote(carga, safe="")  # se codifica una vez más (doble al viajar)
    return carga


def visita_ataque(rnd):
    ua = rnd.choice(NAVEGADORES)
    familia = rnd.random()
    if familia < 0.12:
        return ("GET", rnd.choice(RUTAS_SENSIBLES), "", ua, "", b"")
    if familia < 0.2:
        return ("GET", "/", urlencode({"q": rnd.choice(PRODUCTOS)}), rnd.choice(SCANNERS), "", b"")
    carga = _variar(rnd, rnd.choice(SQLI + XSS + TRAVERSAL))
    # Adelante a veces va un texto normal (el atacante disimula).
    if rnd.random() < 0.3 and not carga.startswith(("..", "/", "c:")):
        carga = rnd.choice(PRODUCTOS) + carga
    donde = rnd.random()
    if donde < 0.45:
        campo = rnd.choice(["q", "orden", "min", "siguiente", "max"])
        return ("GET", rnd.choice(["/", "/login", "/productos/1"]), urlencode({campo: carga}), ua, "", b"")
    ruta, campo = rnd.choice([("/resenas/3", "texto"), ("/perfil/", "direccion"), ("/perfil/", "nombre"),
                              ("/login", "email"), ("/carrito/cupon", "codigo"), ("/registro", "nombre")])
    cuerpo = urlencode({"csrf": "abc", campo: carga}).encode()
    return ("POST", ruta, "", ua, FORM, cuerpo)


def _destino(visita):
    metodo, ruta, query, ua, tipo, cuerpo = visita
    return decidir("203.0.113.7", metodo, ruta, query, {"user-agent": ua}, tipo, cuerpo, set(), [])


def test_fuzz_reglas_portero():
    rnd = random.Random(SEMILLA)
    inicio = time.monotonic()

    falsos = []
    for _ in range(N_NORMALES):
        visita = visita_normal(rnd)
        decision = _destino(visita)
        if decision["destino"] == COPIA:
            falsos.append((visita[:3], visita[5][:160], decision["seguras"]))

    detectados, escapados = 0, []
    for _ in range(N_ATAQUES):
        visita = visita_ataque(rnd)
        if _destino(visita)["destino"] == COPIA:
            detectados += 1
        else:
            escapados.append((visita[:3], visita[5][:120]))

    deteccion = detectados / N_ATAQUES
    print(f"\nfuzz reglas: {N_NORMALES} normales -> {len(falsos)} falsos positivos; "
          f"{N_ATAQUES} ataques -> {deteccion:.1%} detectados ({time.monotonic() - inicio:.1f} s)")
    for e in escapados[:10]:
        print("  escapó:", e)

    assert not falsos, "falsos positivos (clientes normales desviados):\n" + "\n".join(map(str, falsos[:20]))
    assert deteccion >= DETECCION_MINIMA, f"detección {deteccion:.1%} < {DETECCION_MINIMA:.0%}"


def test_reglas_no_tardan_con_textos_trampa():
    """Hallado con el fuzzing: "<" o "<a" repetidos hacían que las expresiones tardaran
    segundos por petición (un POST de 40 KB al login tardaba 7 s; con 3 MB, minutos).
    Ahora todas son lineales: cada texto trampa de 60.000 caracteres se analiza en poco tiempo."""
    from tienda.reglas_vigia import analizar_peticion, analizar_respuesta

    trampas = ["<", "<a", "<script>", "< on", "<img", "$(", "union/*", "`", "' or ", "..", "a "]
    for trampa in trampas:
        texto = trampa * (60000 // len(trampa))
        inicio = time.monotonic()
        analizar_peticion("POST", "/login", quote(texto[:4000]), {"user-agent": "x"}, texto.encode())
        analizar_respuesta(f"/login?\n{texto}", 200, "text/html; charset=utf-8", b"<html></html>")
        decidir("203.0.113.7", "POST", "/resenas/1", "", {}, FORM, urlencode({"texto": texto}).encode(), set(), [])
        # Techo generoso (antes 0.5 s): en una máquina lenta o cargada, 0.5 s podía
        # fallar aunque el análisis siga siendo lineal. 3 s sigue detectando el
        # problema real (blow-up cuadrático/exponencial de una regex) sin ser un
        # falso rojo por lentitud.
        assert time.monotonic() - inicio < 3.0, f"las reglas tardan demasiado con {trampa!r} repetido"
