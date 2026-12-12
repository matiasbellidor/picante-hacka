"""Informe de ataques para mostrar: INFORME_ATAQUES.md, en español simple.

Una fila por ataque único (el mismo criterio que generar_pruebas.py): hora, IP
(enmascarada), qué intentó, categoría OWASP Top 10 2021, dónde cayó (real o copia),
la prueba generada, si esa prueba pasa o falla contra la tienda real y qué lo frena
en nuestro código. Al final, un resumen.

De dónde saca los ataques:
- Con portero (por defecto): portero/decisiones.jsonl + portero/copia.jsonl.
- Sin portero (producción actual): --registro ARCHIVO, el registro de la tienda
  (formato de tienda/registro.py). Si la IP es 127.0.0.1 (túnel o proxy), usa la
  primera IP de X-Forwarded-For, marcada con * (puede ser falsa).

Las pruebas se escriben en un archivo aparte (--pruebas, por defecto al lado del
informe) y se corren con pytest contra una tienda real NUEVA (test client y base
temporal; nunca la tienda en producción ni su registro).

Uso:
    python -m portero.informe
    python -m portero.informe --registro /ruta/registro.jsonl --salida /tmp/INFORME_ATAQUES.md
    python -m portero.informe --sin-correr      # no corre las pruebas

El informe tiene datos de ataques reales: NO subirlo al repo (está en .gitignore).
"""

import argparse
import ipaddress
import os
import pprint
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime

from portero.generar_pruebas import (
    CARPETA,
    MAX_ATAQUES,
    METODOS,
    PLANTILLA,
    RAIZ,
    _pares,
    _pares_de_texto,
    _query_como_registro,
    _tipos_registro,
    juntar_ataques,
    leer_jsonl,
)

NOMBRE_PRUEBA = "test_ataque_grabado_contra_la_real"
TIEMPO_MAXIMO = 900          # segundos para correr todas las pruebas
LOCALES = {"127.0.0.1", "::1"}

# Qué intentó, en palabras simples (por etiqueta).
FRASES = {
    "xss_reflejado": "Meter código JavaScript, y la tienda lo devolvió tal cual",
    "fuga_secreto": "Sacar contraseñas o claves, y la respuesta trajo datos secretos",
    "fuga_error_sql": "Romper la base de datos, y la tienda mostró el error SQL",
    "sqli": "Meter código de base de datos (SQL) para saltear controles o leer datos",
    "cmdi": "Meter comandos del sistema operativo del servidor",
    "xss": "Meter código JavaScript para que corra en el navegador de otra persona",
    "ssrf": "Hacer que el servidor visite una dirección interna",
    "traversal": "Usar ../ para leer archivos del servidor",
    "jwt_none": "Falsificar el token de sesión (JWT sin firma)",
    "mass_assignment": "Mandar campos de más (por ejemplo rol=admin) para darse permisos",
    "precio": "Cambiar el precio, la cantidad o el pago a mano",
    "idor": "Mirar datos de otro usuario cambiando el número en la dirección",
    "fuerza_bruta": "Probar muchas contraseñas en el login",
    "ruta_sensible": "Buscar archivos secretos (claves, copias de la base, paneles)",
    "trampa": "Pedir una ruta trampa que ningún cliente pide",
    "scanner": "Usar una herramienta automática de ataque",
    "flood": "Mandar demasiadas peticiones seguidas",
    "fuga_stacktrace": "Provocar un error interno, y la tienda mostró detalles",
    "error_servidor": "Provocar un error 500 en la tienda",
}
# Orden de importancia: la primera etiqueta que aparece es la "principal" de la fila.
PRIORIDAD = list(FRASES)

# OWASP Top 10 2021.
OWASP = {
    "sqli": "A03 Injection",
    "xss": "A03 Injection",
    "xss_reflejado": "A03 Injection",
    "cmdi": "A03 Injection",
    "fuga_error_sql": "A03 Injection",
    "traversal": "A01 Broken Access Control",
    "idor": "A01 Broken Access Control",
    "fuga_secreto": "A01 Broken Access Control",
    "ssrf": "A10 Server-Side Request Forgery",
    "ruta_sensible": "A05 Security Misconfiguration",
    "trampa": "A05 Security Misconfiguration",
    "scanner": "A05 Security Misconfiguration",
    "fuga_stacktrace": "A05 Security Misconfiguration",
    "error_servidor": "A05 Security Misconfiguration",
    "precio": "A04 Insecure Design",
    "flood": "A04 Insecure Design",
    "mass_assignment": "A08 Software and Data Integrity Failures",
    "jwt_none": "A07 Identification and Authentication Failures",
    "fuerza_bruta": "A07 Identification and Authentication Failures",
}

# Qué lo frena en nuestro código: (etiqueta, prefijo de ruta) -> texto. "" = cualquier ruta.
# Se usa el prefijo más largo que coincide.
FRENOS = {
    ("sqli", ""): "consultas con ? (parametrizadas) en todos los módulos, ej. tienda/catalogo.py:inicio",
    ("sqli", "/"): "consultas con ? (parametrizadas) en tienda/catalogo.py:inicio",
    ("sqli", "/login"): "consulta con ? en tienda/auth.py:login",
    ("sqli", "/registro"): "INSERT con ? en tienda/auth.py:registro",
    ("sqli", "/perfil"): "UPDATE con ? en tienda/perfil.py:ver",
    ("sqli", "/resenas"): "INSERT con ? en tienda/resenas.py:publicar",
    ("sqli", "/carrito"): "consultas con ? en tienda/carrito.py:agregar",
    ("sqli", "/pedidos"): "consultas con ? en tienda/pedidos.py:pedido_propio",
    ("sqli", "/productos"): "consulta con ? en tienda/catalogo.py:detalle",
    ("xss", ""): "las plantillas escapan todo (nunca |safe) en tienda/templates/ + CSP en tienda/seguridad.py:_headers",
    ("xss", "/login"): "plantilla escapada + 'siguiente' solo acepta rutas internas: tienda/auth.py:_destino_seguro",
    ("xss", "/perfil"): "plantilla escapada + tienda/perfil.py:ver (texto_limpio) + CSP en tienda/seguridad.py:_headers",
    ("xss", "/resenas"): "plantilla escapada + tienda/resenas.py:publicar (texto_limpio) + CSP en tienda/seguridad.py:_headers",
    ("xss", "/registro"): "plantilla escapada + tienda/auth.py:registro (texto_limpio) + CSP en tienda/seguridad.py:_headers",
    ("xss_reflejado", ""): "REVISAR: la tienda devolvió el código sin escapar",
    ("cmdi", ""): "la tienda no ejecuta comandos del sistema; el texto va como dato con ? (ej. tienda/catalogo.py:inicio)",
    ("ssrf", ""): "la tienda nunca descarga URLs; 'siguiente' solo acepta rutas internas: tienda/auth.py:_destino_seguro",
    ("traversal", ""): "Flask solo sirve /static (no sale de la carpeta); las imágenes subidas tienen nombre al azar: tienda/admin.py:_guardar_imagen",
    ("jwt_none", ""): "no usamos JWT: la sesión es una cookie firmada con SECRET_KEY (tienda/seguridad.py:iniciar_sesion)",
    ("mass_assignment", ""): "el rol se revisa en el servidor: tienda/seguridad.py:admin_requerido",
    ("mass_assignment", "/perfil"): "lista blanca, solo nombre y dirección: tienda/perfil.py:ver",
    ("mass_assignment", "/registro"): "el rol siempre es 'cliente', no se lee del formulario: tienda/auth.py:registro",
    ("precio", ""): "el precio sale de la base y la cantidad va de 1 a 20: tienda/carrito.py:leer_cantidad",
    ("precio", "/pedidos/checkout"): "el total se calcula en el servidor: tienda/pedidos.py:checkout",
    ("precio", "/pedidos/webhook-pago"): "firma HMAC y monto exacto: tienda/pedidos.py:procesar_aviso_pago",
    ("idor", ""): "solo los pedidos del usuario logueado: tienda/pedidos.py:pedido_propio",
    ("idor", "/resenas"): "solo las reseñas propias: tienda/resenas.py:borrar",
    ("idor", "/admin"): "rol revisado en el servidor: tienda/seguridad.py:admin_requerido",
    ("fuerza_bruta", ""): "límite de intentos por IP y por cuenta: tienda/auth.py:login + tienda/seguridad.py:demasiados_intentos",
    ("flood", ""): "límite solo en login y registro (tienda/seguridad.py:demasiados_intentos); el resto no tiene",
    ("ruta_sensible", ""): "no existe: 404 genérico; .env y la base nunca se sirven (Flask solo sirve /static)",
    ("trampa", ""): "ruta trampa: 404 normal y queda anotada en tienda/registro.py:_trampa",
    ("scanner", ""): "nada especial: cada prueba la frena su defensa; la IP queda anotada en tienda/registro.py:_anotar",
    ("fuga_secreto", ""): "REVISAR: la respuesta trajo datos secretos",
    ("fuga_error_sql", ""): "REVISAR: la tienda mostró un error de base de datos",
    ("fuga_stacktrace", ""): "errores genéricos en tienda/__init__.py:error_interno (REVISAR la causa)",
    ("error_servidor", ""): "errores genéricos en tienda/__init__.py:error_interno (REVISAR la causa)",
}

# Caracteres que suelen tener los valores de ataque (para elegir qué campo mostrar).
SOSPECHOSOS = re.compile(r"[<>'\";|`$]|\.\./|https?:|\{\{")


# --- Texto seguro para la tabla Markdown ----------------------------------------

def celda(texto, largo=60):
    """Texto del atacante -> seguro dentro de una tabla Markdown (sin saltos, sin |, sin `)."""
    texto = "".join(c if c.isprintable() else " " for c in str(texto))
    texto = texto.replace("`", "'").strip()
    if len(texto) > largo:
        texto = texto[:largo - 1] + "…"
    return texto.replace("|", "\\|")


def codigo(texto, largo=60):
    """Igual que celda() pero en `código` (se ve tal cual, nada se interpreta como HTML)."""
    return f"`{celda(texto, largo) or ' '}`"


def enmascarar(ip):
    """198.51.100.136 -> 198.51.x.x ; 2001:db8::1 -> 2001:db8:x:x. Lo que no es IP -> '?'."""
    marca = "*" if str(ip).endswith("*") else ""
    try:
        direccion = ipaddress.ip_address(str(ip).rstrip("*"))
    except ValueError:
        return "?"
    if direccion.version == 4:
        a, b, _c, _d = str(direccion).split(".")
        return f"{a}.{b}.x.x{marca}"
    grupos = direccion.exploded.split(":")
    return f"{int(grupos[0], 16):x}:{int(grupos[1], 16):x}:x:x{marca}"


def origen(entrada):
    """IP del visitante. Detrás de un túnel la tienda ve 127.0.0.1: se usa X-Forwarded-For (con *)."""
    ip = str(entrada.get("ip") or "?")
    if ip in LOCALES and entrada.get("xff"):
        return str(entrada["xff"]).split(",")[0].strip()[:45] + "*"
    return ip


def hora_corta(hora):
    texto = str(hora or "")
    return texto[11:19] if re.fullmatch(r"\d\d:\d\d:\d\d", texto[11:19]) else "?"


# --- Juntar eventos y ataques (mismo criterio que generar_pruebas.py) ------------

def _clave(metodo, ruta, params, form, ua, etiquetas):
    form = [(k, v) for k, v in form if k.lower() != "csrf"]
    ua = str(ua or "")[:200] if "scanner" in etiquetas else ""
    return (str(metodo or "GET").upper(), str(ruta or "/"), tuple(params), tuple(form), ua)


def eventos_del_portero(decisiones, copia):
    """Cada visita con etiquetas -> evento con hora, IP, destino y la clave del ataque."""
    de_la_copia = {}
    for e in copia:
        clave = (e.get("ip"), e.get("metodo"), e.get("ruta"), (e.get("query") or "")[:500])
        de_la_copia.setdefault(clave, set()).update(_tipos_registro(e))

    eventos, vistas = [], set()
    for d in decisiones:
        params = _pares(d.get("params"))
        clave_registro = (d.get("ip"), d.get("metodo"), d.get("ruta"), _query_como_registro(params))
        etiquetas = set(d.get("etiquetas") or []) | set(d.get("seguras") or [])
        if d.get("destino") == "copia":
            vistas.add(clave_registro)
            etiquetas |= de_la_copia.get(clave_registro, set())
        if not etiquetas or d.get("destino") not in ("copia", "real"):
            continue
        eventos.append({
            "hora": d.get("hora"), "ip": str(d.get("ip") or "?"), "destino": d.get("destino"),
            "etiquetas": etiquetas,
            "clave": _clave(d.get("metodo"), d.get("ruta"), params, _pares(d.get("form")), d.get("ua"), etiquetas),
        })
    # Peticiones de la copia que el portero no anotó (no debería pasar).
    for e in copia:
        clave_registro = (e.get("ip"), e.get("metodo"), e.get("ruta"), (e.get("query") or "")[:500])
        etiquetas = _tipos_registro(e)
        if clave_registro in vistas or not etiquetas:
            continue
        eventos.append({
            "hora": e.get("hora"), "ip": origen(e), "destino": "copia", "etiquetas": etiquetas,
            "clave": _clave(e.get("metodo"), e.get("ruta"), _pares_de_texto(e.get("query")),
                            _pares_de_texto(e.get("cuerpo")), e.get("ua"), etiquetas),
        })
    return eventos


def eventos_del_registro(registro):
    """Registro de la tienda (sin portero): todo cayó en la real."""
    eventos = []
    for e in registro:
        etiquetas = _tipos_registro(e)
        if not etiquetas:
            continue
        eventos.append({
            "hora": e.get("hora"), "ip": origen(e), "destino": "real", "etiquetas": etiquetas,
            "clave": _clave(e.get("metodo"), e.get("ruta"), _pares_de_texto(e.get("query")),
                            _pares_de_texto(e.get("cuerpo")), e.get("ua"), etiquetas),
        })
    return eventos


def _clave_de_ataque(ataque):
    return (ataque["metodo"], ataque["ruta"], tuple(ataque["params"]), tuple(ataque["form"]), ataque["ua"])


def _orden(ataque):
    return (ataque["ruta"], ataque["metodo"], repr(ataque["params"]), repr(ataque["form"]), ataque["ua"])


def armar_ataques(eventos, con_prueba):
    """Agrupa los eventos por ataque único.

    con_prueba: ataques en el orden de generar_pruebas.py (los números de prueba coinciden
    con tests/test_desde_ataques.py). Los ataques que no están ahí (los que el portero dejó
    pasar a la real) van después, con su propia prueba.
    """
    grupos = {}
    for evento in sorted(eventos, key=lambda e: str(e.get("hora") or "")):
        grupo = grupos.setdefault(evento["clave"], {"eventos": [], "etiquetas": set()})
        grupo["eventos"].append(evento)
        grupo["etiquetas"] |= evento["etiquetas"]

    ordenados = [dict(a) for a in con_prueba]
    conocidas = {_clave_de_ataque(a) for a in ordenados}
    resto = []
    for (metodo, ruta, params, form, ua), grupo in grupos.items():
        if (metodo, ruta, params, form, ua) in conocidas or metodo not in METODOS or not ruta.startswith("/"):
            continue
        resto.append({"metodo": metodo, "ruta": ruta, "params": list(params), "form": list(form),
                      "ua": ua, "etiquetas": sorted(grupo["etiquetas"])})
    ordenados += sorted(resto, key=_orden)

    ataques = []
    for numero, ataque in enumerate(ordenados, 1):
        grupo = grupos.get(_clave_de_ataque(ataque), {"eventos": [], "etiquetas": set()})
        ataque["etiquetas"] = sorted(set(ataque["etiquetas"]) | grupo["etiquetas"])
        ataque["eventos"] = grupo["eventos"]
        ataque["prueba"] = id_prueba(numero, ataque) if numero <= MAX_ATAQUES else None
        ataques.append(ataque)
    return ataques


def id_prueba(numero, ataque):
    """Igual que generar_pruebas._id, pero solo ASCII (pytest escapa lo demás)."""
    texto = f"{numero:03d}-{ataque['metodo']}-{ataque['ruta'][:40]}-{'+'.join(ataque['etiquetas'])}"
    return re.sub(r"[^A-Za-z0-9_./+-]", "_", texto)


# --- Escribir y correr las pruebas -------------------------------------------------

def escribir_pruebas(ataques, ruta):
    con_prueba = [a for a in ataques if a["prueba"]]
    datos = [{"metodo": a["metodo"], "ruta": a["ruta"], "params": [tuple(p) for p in a["params"]],
              "form": [tuple(p) for p in a["form"]], "ua": a["ua"], "etiquetas": a["etiquetas"]}
             for a in con_prueba]
    texto = PLANTILLA.format(
        fecha=datetime.now().strftime("%Y-%m-%d %H:%M"),
        cantidad=len(con_prueba),
        ataques=pprint.pformat(datos, width=110, sort_dicts=False),
        ids=pprint.pformat([a["prueba"] for a in con_prueba], width=110),
    )
    texto = texto.replace("python -m portero.generar_pruebas", "python -m portero.informe", 1)
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as archivo:
        archivo.write(texto)


def correr_pruebas(ruta_pruebas):
    """Corre las pruebas con pytest. Devuelve {id: ("pasa"|"FALLA"|"error"|"omitida", mensaje)}.

    Usa los fixtures de tests/conftest.py (-p conftest), una base temporal por prueba y un
    registro temporal: no toca la base ni el registro de la tienda de verdad.
    """
    with tempfile.TemporaryDirectory(prefix="informe-") as carpeta:
        xml = os.path.join(carpeta, "resultado.xml")
        entorno = dict(os.environ)
        entorno["REGISTRO_ARCHIVO"] = os.path.join(carpeta, "registro.jsonl")
        entorno["PYTHONPATH"] = os.pathsep.join(
            [os.path.join(RAIZ, "tests"), RAIZ] + ([entorno["PYTHONPATH"]] if entorno.get("PYTHONPATH") else []))
        comando = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "conftest",
                   f"--junitxml={xml}", "-o", "junit_family=xunit2", ruta_pruebas]
        try:
            subprocess.run(comando, cwd=RAIZ, env=entorno, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=TIEMPO_MAXIMO, check=False)
        except subprocess.TimeoutExpired:
            return {}
        if not os.path.exists(xml):
            return {}
        return leer_resultados(xml)


def leer_resultados(ruta_xml):
    resultados = {}
    for caso in ET.parse(ruta_xml).getroot().iter("testcase"):
        nombre = caso.get("name", "")
        encontrado = re.fullmatch(re.escape(NOMBRE_PRUEBA) + r"\[(.*)\]", nombre)
        if not encontrado:
            continue
        resultado, mensaje = "pasa", ""
        for hijo, texto in (("failure", "FALLA"), ("error", "error"), ("skipped", "omitida")):
            nodo = caso.find(hijo)
            if nodo is not None:
                resultado, mensaje = texto, (nodo.get("message") or "").splitlines()[0:1]
                mensaje = mensaje[0] if mensaje else ""
                break
        resultados[encontrado.group(1)] = (resultado, mensaje)
    return resultados


# --- Armar el informe ----------------------------------------------------------------

def principal(etiquetas):
    for tipo in PRIORIDAD:
        if tipo in etiquetas:
            return tipo
    return sorted(etiquetas)[0] if etiquetas else ""


def _ordenadas(etiquetas):
    return sorted(etiquetas, key=lambda t: PRIORIDAD.index(t) if t in PRIORIDAD else len(PRIORIDAD))


def _campo_mostrado(ataque):
    pares = [(k, v) for k, v in ataque["params"] + ataque["form"] if v != "***"]
    for k, v in pares:
        if SOSPECHOSOS.search(v):
            return f"{k}={v}"
    for k, v in pares:
        if k.lower() in ("rol", "role", "precio", "cantidad", "admin", "is_admin", "monto", "total"):
            return f"{k}={v}"
    return f"{pares[0][0]}={pares[0][1]}" if pares else ""


def que_intento(ataque):
    tipo = principal(ataque["etiquetas"])
    frase = FRASES.get(tipo, "Algo raro")
    if tipo == "scanner" and ataque["ua"]:
        frase += f" ({celda(ataque['ua'].split('/')[0].split(' ')[0], 20)})"
    otras = [FRASES[t].split(" (")[0].lower() for t in _ordenadas(ataque["etiquetas"])
             if t != tipo and t in FRASES and t not in ("trampa", "ruta_sensible", "scanner")]
    if otras and tipo not in ("trampa", "ruta_sensible"):
        frase += "; también: " + "; ".join(otras[:2])
    detalle = f"{codigo(ataque['metodo'] + ' ' + ataque['ruta'], 40)}"
    campo = _campo_mostrado(ataque)
    if campo:
        detalle += f" con {codigo(campo, 50)}"
    return f"{frase}. Mandó {detalle}"


def categorias(etiquetas):
    vistas = []
    for tipo in _ordenadas(etiquetas):
        categoria = OWASP.get(tipo)
        if categoria and categoria not in vistas:
            vistas.append(categoria)
    return vistas


def freno(tipo, ruta):
    mejor, largo = None, -1
    for (etiqueta, prefijo), texto in FRENOS.items():
        if etiqueta != tipo:
            continue
        coincide = prefijo == "" or ruta == prefijo or (prefijo != "/" and ruta.startswith(prefijo + "/"))
        if coincide and len(prefijo) > largo:
            mejor, largo = texto, len(prefijo)
    return mejor


def que_lo_frena(ataque):
    textos = []
    tipos = _ordenadas(ataque["etiquetas"])
    # Si ya está la defensa de un ataque concreto, la trampa/scanner no agregan nada.
    concretos = [t for t in tipos if t not in ("trampa", "scanner")]
    for tipo in concretos or tipos:
        texto = freno(tipo, ataque["ruta"])
        if texto and texto not in textos:
            textos.append(texto)
    return "; ".join(textos) or "-"


def donde_cayo(ataque):
    destinos = {e["destino"] for e in ataque["eventos"]}
    if destinos == {"copia"}:
        return "copia (trampa)"
    if destinos == {"real"}:
        return "real"
    if destinos:
        return "copia y real"
    return "?"


def _ips(ataque):
    ips = []
    for evento in ataque["eventos"]:
        if evento["ip"] not in ips:
            ips.append(evento["ip"])
    if not ips:
        return "?"
    texto = enmascarar(ips[0])
    return texto + (f" (+{len(ips) - 1})" if len(ips) > 1 else "")


def armar_informe(ataques, resultados, fuente, ruta_pruebas, corrio):
    filas = sorted(ataques, key=lambda a: str(a["eventos"][0]["hora"]) if a["eventos"] else "~")
    horas = sorted(str(e.get("hora")) for a in ataques for e in a["eventos"] if e.get("hora"))
    lineas = [
        "# Informe de ataques",
        "",
        f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M')}. Fuente: {fuente}.",
    ]
    if horas:
        lineas.append(f"Período: {horas[0][:19].replace('T', ' ')} a {horas[-1][:19].replace('T', ' ')}.")
    lineas += [
        "",
        "Una fila por ataque único (mismo método, ruta y datos enviados). Las IPs se muestran a medias.",
        "La prueba repite el ataque contra una tienda real nueva (base temporal) y revisa: sin error 500,",
        "sin fugas (contraseñas, claves, datos de otro usuario) y sin devolver el ataque sin escapar.",
        f"Nombre completo de cada prueba: `{NOMBRE_PRUEBA}[<prueba generada>]`.",
        "",
        "| # | Hora | IP | Qué intentó | OWASP 2021 | Dónde cayó | Prueba generada | Resultado contra la real | Qué lo frena en nuestro código |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    fallas = []
    for n, ataque in enumerate(filas, 1):
        hora = hora_corta(ataque["eventos"][0]["hora"]) if ataque["eventos"] else "?"
        veces = len(ataque["eventos"])
        if veces > 1:
            hora += f" (x{veces})"
        if ataque["prueba"] is None:
            prueba, resultado = "sin prueba (tope)", "-"
        else:
            prueba = codigo(ataque["prueba"], 80)
            if not corrio:
                resultado = "sin correr"
            else:
                resultado, mensaje = resultados.get(ataque["prueba"], ("sin resultado", ""))
                if resultado == "FALLA":
                    resultado = "**FALLA**"
                    fallas.append((ataque, mensaje))
                elif resultado == "error":
                    fallas.append((ataque, mensaje))
        lineas.append(
            f"| {n} | {hora} | {_ips(ataque)} | {que_intento(ataque)} | {', '.join(categorias(ataque['etiquetas'])) or '-'} | "
            f"{donde_cayo(ataque)} | {prueba} | {resultado} | {celda(que_lo_frena(ataque), 200)} |"
        )
    if not filas:
        lineas.append("| - | - | - | No hubo ataques | - | - | - | - | - |")

    # --- Resumen ---
    en_trampa = sum(1 for a in ataques if any(e["destino"] == "copia" for e in a["eventos"]))
    pruebas = sum(1 for a in ataques if a["prueba"])
    ips = {e["ip"] for a in ataques for e in a["eventos"]}
    peticiones = sum(len(a["eventos"]) for a in ataques)
    lineas += [
        "",
        "## Resumen",
        "",
        f"- **{len(ataques)} ataques únicos** ({peticiones} peticiones con etiqueta de ataque, "
        f"{len(ips)} {'IP distinta' if len(ips) == 1 else 'IPs distintas'}).",
        f"- **{en_trampa} en la trampa** (tienda copia con datos falsos); {len(ataques) - en_trampa} llegaron a la real.",
        f"- **{pruebas} pruebas generadas** (archivo: `{celda(ruta_pruebas, 200)}`).",
    ]
    if corrio:
        lineas.append(f"- **{len(fallas)} fallas reales encontradas** (pruebas que fallan contra la tienda real).")
    else:
        lineas.append("- Fallas reales: no se corrieron las pruebas (--sin-correr).")
    conteo = Counter(c for a in ataques for c in categorias(a["etiquetas"]))
    if conteo:
        lineas += ["", "Por categoría OWASP Top 10 2021:", ""]
        lineas += [f"- {categoria}: {cantidad}" for categoria, cantidad in sorted(conteo.items())]
    if fallas:
        lineas += ["", "### Fallas para arreglar", ""]
        for ataque, mensaje in fallas:
            lineas.append(f"- {codigo(ataque['prueba'], 80)}: {celda(mensaje, 200) or 'ver la salida de pytest'}")
    if any(str(e["ip"]).endswith("*") for a in ataques for e in a["eventos"]):
        lineas += ["", "\\* IP sacada de X-Forwarded-For (la tienda la vio como 127.0.0.1). Puede ser falsa."]
    lineas += [
        "",
        "Volver a correr las pruebas:",
        "",
        "```",
        f"PYTHONPATH=tests python -m pytest -q -p no:cacheprovider -p conftest {ruta_pruebas}",
        "```",
        "",
    ]
    return "\n".join(lineas)


def main(argumentos=None):
    parser = argparse.ArgumentParser(description="Genera INFORME_ATAQUES.md con una fila por ataque único.")
    parser.add_argument("--decisiones", default=os.environ.get("PORTERO_DECISIONES") or os.path.join(CARPETA, "decisiones.jsonl"))
    parser.add_argument("--copia", default=os.path.join(CARPETA, "copia.jsonl"), help="registro de la tienda copia")
    parser.add_argument("--registro", default=None,
                        help="registro de la tienda (sin portero); si se da, se usa en vez de decisiones/copia")
    parser.add_argument("--salida", default=os.path.join(RAIZ, "INFORME_ATAQUES.md"))
    parser.add_argument("--pruebas", default=None,
                        help="archivo de pruebas (por defecto INFORME_ATAQUES_pruebas.py al lado del informe)")
    parser.add_argument("--sin-correr", action="store_true", help="no correr las pruebas")
    opciones = parser.parse_args(argumentos)

    if opciones.registro:
        # Igual que la tienda: el archivo rotado (.1) va primero.
        registro = leer_jsonl(opciones.registro + ".1") + leer_jsonl(opciones.registro)
        eventos = eventos_del_registro(registro)
        con_prueba = juntar_ataques([], registro)
        fuente = "registro de la tienda (sin portero)"
    else:
        decisiones, copia = leer_jsonl(opciones.decisiones), leer_jsonl(opciones.copia)
        eventos = eventos_del_portero(decisiones, copia)
        con_prueba = juntar_ataques(decisiones, copia)
        fuente = "portero (decisiones + tienda copia)"

    ataques = armar_ataques(eventos, con_prueba)
    salida = os.path.abspath(opciones.salida)
    ruta_pruebas = os.path.abspath(opciones.pruebas or os.path.join(os.path.dirname(salida), "INFORME_ATAQUES_pruebas.py"))
    escribir_pruebas(ataques, ruta_pruebas)

    corrio = not opciones.sin_correr and any(a["prueba"] for a in ataques)
    resultados = correr_pruebas(ruta_pruebas) if corrio else {}
    texto = armar_informe(ataques, resultados, fuente, ruta_pruebas, corrio)
    # 0o600: el informe tiene IPs y ataques reales.
    fd = os.open(salida, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as archivo:
        archivo.write(texto)

    fallas = sum(1 for r, _m in resultados.values() if r in ("FALLA", "error"))
    print(f"{len(ataques)} ataques únicos, {sum(1 for a in ataques if a['prueba'])} pruebas"
          + (f", {fallas} fallas" if corrio else " (sin correr)") + f" -> {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
