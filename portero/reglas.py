"""Decisión del portero: ¿esta visita va a la tienda real o a la copia?

Reutiliza las reglas del Vigía (tienda/reglas_vigia.py) y la lista de rutas trampa
(tienda/registro.py) SIN cambiarlas: acá solo se elige qué etiquetas alcanzan para
desviar y se agregan cuidados para no desviar nunca a un cliente normal.

Etiquetas que DESVÍAN (seguras): trampa, ruta_sensible, sqli, xss, traversal, scanner, id_gigante.
Etiquetas que solo se ANOTAN (dudosas): idor, precio, mass_assignment, cmdi, ssrf, jwt_none...
Ante la duda, a la real.

Cuidados para evitar falsos positivos:
- Los campos secretos del formulario (clave, csrf, tarjeta...) no se analizan: una
  contraseña como  Hola'#2026  no puede desviar a nadie.
- En el texto libre del formulario (reseñas, nombre, dirección) la inyección SQL solo
  cuenta con señales fuertes (union select, or 1=1, sleep(...)...). Una reseña como
  "Muy bueno 'de verdad' -- 10 puntos" no desvía.
- No se miran cookies ni Referer para desviar (el Referer repite la página anterior).

Todo es una función pura: recibe la petición y devuelve la decisión. El estado
(IPs marcadas) lo maneja portero.py.
"""

import ipaddress
import re
from urllib.parse import parse_qsl, urlencode

from tienda.registro import CAMPO_SENSIBLE, RUTAS_TRAMPA
from tienda.reglas_vigia import analizar_peticion

# Con cualquiera de estas, la visita se desvía a la copia (y la IP queda marcada).
ETIQUETAS_SEGURAS = {"trampa", "ruta_sensible", "sqli", "xss", "traversal", "scanner", "id_gigante"}

# Un id numérico de 10 dígitos o más en la ruta (/productos/99999999999999999999,
# /pedidos/12345678901): ningún cliente real usa ids así. Cuenta como trampa.
ID_GIGANTE = re.compile(r"/\d{10,}(?=/|$)")

# Inyección SQL "fuerte": la única que cuenta cuando aparece en el texto libre del formulario.
SQLI_FUERTE = re.compile(
    r"union(\s|/\*[^*]*\*/)+(all\s+)?select|information_schema|sleep\s*\(\s*\d|benchmark\s*\("
    r"|;\s*(drop|delete|insert|update)\s|\bor\s+1\s*=\s*1|'\s*(or|and)\s+'[^']*'\s*=\s*'",
    re.I | re.S,
)

# Destinos posibles.
REAL = "real"
COPIA = "copia"


# --- Lista blanca --------------------------------------------------------------

def leer_lista_blanca(texto):
    """'1.2.3.4, 10.0.0.0/8' -> lista de redes. Lo que no se entiende se ignora y se avisa."""
    redes, invalidas = [], []
    for parte in (texto or "").replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        try:
            redes.append(ipaddress.ip_network(parte, strict=False))
        except ValueError:
            invalidas.append(parte)
    return redes, invalidas


def en_lista_blanca(ip, redes):
    try:
        direccion = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(direccion in red for red in redes)


# --- Analizar la petición --------------------------------------------------------

def es_trampa(ruta):
    """Mismo criterio que la tienda (registro.py)."""
    return (ruta.rstrip("/") or "/").lower() in RUTAS_TRAMPA


def sin_secretos(pares):
    """Pares (campo, valor) con los valores secretos reemplazados por ***."""
    return [(k, "***" if CAMPO_SENSIBLE.search(k) else v) for k, v in pares]


_BORDE_MULTIPART = re.compile(r";\s*boundary=(?:\"([^\"]+)\"|([^;\s]+))", re.I)
_NOMBRE_PARTE = re.compile(r'name="([^"]*)"', re.I)


def _pares_multipart(tipo_contenido, cuerpo):
    """Campos de texto de un multipart/form-data, como (nombre, valor).

    La tienda (Flask) lee el multipart como request.form igual que un urlencoded, así que
    el portero tiene que analizarlo igual: si no, un ataque mandado como multipart se cuela
    a la real sin que nadie lo marque. Las partes que son archivos (tienen filename) se
    saltean: van a request.files, no al formulario (y ahí no se analiza el contenido)."""
    borde = _BORDE_MULTIPART.search(tipo_contenido or "")
    if not borde:
        return []
    marca = ("--" + (borde.group(1) or borde.group(2))).encode("latin-1", errors="replace")
    pares = []
    for bloque in cuerpo.split(marca):
        cabeza, sep, valor = bloque.partition(b"\r\n\r\n")
        if not sep:
            continue
        cabecera = cabeza.decode("utf-8", errors="replace")
        if "filename=" in cabecera.lower():
            continue   # es un archivo subido, no un campo de formulario
        nombre = _NOMBRE_PARTE.search(cabecera)
        if not nombre:
            continue
        # El valor termina en el \r\n que precede al siguiente borde.
        texto = valor[:-2] if valor.endswith(b"\r\n") else valor
        pares.append((nombre.group(1), texto.decode("utf-8", errors="replace")))
    return pares


def pares_de_formulario(tipo_contenido, cuerpo):
    """Campos de un formulario (urlencoded o multipart). Otros tipos de cuerpo: lista vacía.

    La tienda trata los dos como formulario (request.form); el portero también, para que
    cambiar de urlencoded a multipart no evada la desviación."""
    tipo = (tipo_contenido or "").lower()
    if tipo.startswith("application/x-www-form-urlencoded"):
        try:
            return parse_qsl(cuerpo.decode("utf-8", errors="replace"), keep_blank_values=True)
        except ValueError:
            return []
    if tipo.startswith("multipart/form-data"):
        try:
            return _pares_multipart(tipo_contenido, cuerpo)
        except Exception:
            return []
    return []


def _tipos(hallazgos):
    return {h["tipo"] for h in hallazgos}


def etiquetar(metodo, ruta, query, headers, tipo_contenido="", cuerpo=b""):
    """Devuelve (etiquetas que desvían, todas las etiquetas encontradas), ambas ordenadas.

    headers: diccionario con nombres en minúscula (user-agent, ...).
    """
    # Solo el User-Agent: cookies y Referer no cuentan para desviar.
    ua = {"user-agent": headers.get("user-agent", "")}

    # 1) Ruta + query + User-Agent, sin cuerpo: acá cuentan todas las reglas.
    tipos = _tipos(analizar_peticion(metodo, ruta, query, ua, b""))
    seguras = tipos & ETIQUETAS_SEGURAS

    # 2) Cuerpo del formulario, sin los campos secretos.
    campos = [(k, v) for k, v in pares_de_formulario(tipo_contenido, cuerpo) if not CAMPO_SENSIBLE.search(k)]
    if campos:
        texto = urlencode(campos).encode()
        del_cuerpo = analizar_peticion(metodo, ruta, "", {}, texto)
        tipos_cuerpo = _tipos(del_cuerpo)
        tipos |= tipos_cuerpo
        seguras |= tipos_cuerpo & (ETIQUETAS_SEGURAS - {"sqli"})
        # Inyección SQL en texto libre: solo con señales fuertes.
        if "sqli" in tipos_cuerpo and any(SQLI_FUERTE.search(v) for _k, v in campos):
            seguras.add("sqli")
    elif cuerpo and metodo in ("POST", "PUT", "PATCH"):
        # Cuerpos que no son formulario (JSON, texto): solo se anotan, no desvían.
        tipos |= _tipos(analizar_peticion(metodo, ruta, "", {}, cuerpo[:64 * 1024]))

    if es_trampa(ruta):
        tipos.add("trampa")
        seguras.add("trampa")
    if ID_GIGANTE.search(ruta):
        tipos.add("id_gigante")
        seguras.add("id_gigante")
    return sorted(seguras), sorted(tipos)


def decidir(ip, metodo, ruta, query, headers, tipo_contenido, cuerpo, marcadas, lista_blanca):
    """La decisión completa, sin efectos: devuelve un diccionario con
    destino (real/copia), motivo, etiquetas que desvían, todas las etiquetas y si hay que marcar la IP.

    Orden:
    1. Lista blanca -> real, siempre (aunque parezca ataque).
    2. IP ya marcada -> copia, siempre (el atacante no nota el cambio).
    3. Etiqueta segura -> copia y se marca la IP.
    4. Todo lo demás (incluido lo dudoso) -> real.
    """
    seguras, todas = etiquetar(metodo, ruta, query, headers, tipo_contenido, cuerpo)
    if en_lista_blanca(ip, lista_blanca):
        return {"destino": REAL, "motivo": "lista_blanca", "seguras": seguras, "etiquetas": todas, "marcar": False}
    if ip in marcadas:
        return {"destino": COPIA, "motivo": "ip_marcada", "seguras": seguras, "etiquetas": todas, "marcar": False}
    if seguras:
        return {"destino": COPIA, "motivo": "ataque", "seguras": seguras, "etiquetas": todas, "marcar": True}
    return {"destino": REAL, "motivo": "normal", "seguras": seguras, "etiquetas": todas, "marcar": False}
