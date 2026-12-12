"""Registro de peticiones dentro de la tienda, con etiquetas de ataque y rutas trampa.

Qué hace:
- Anota cada petición en un archivo JSON lines (una línea por petición).
- Etiqueta cada petición con las reglas del Vigía (reglas_vigia.py).
- Rutas trampa (/.env, /.git/config...): solo anotan y responden el 404 normal.
- Comando `flask --app tienda ataques`: resumen para leer después del ataque.

Reglas de seguridad:
- Nunca se guardan contraseñas, CSRF, tarjetas, cookies ni el header Authorization.
- El registro NO se muestra en ninguna página web. Solo se lee con el comando.
- Si escribir falla, la tienda sigue funcionando igual.

Archivo: variable de entorno REGISTRO_ARCHIVO (por defecto instance/registro.jsonl).
"""

import json
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import urlencode

import click
from flask import abort, current_app, g, request, session

from .reglas_vigia import CATALOGO, Comportamiento, analizar_peticion, analizar_respuesta

# Rutas que ningún usuario normal pide. No existen: responden el mismo 404 que cualquier otra.
RUTAS_TRAMPA = {"/.env", "/.git/config", "/backup.sql", "/admin-viejo", "/wp-login.php"}
PUNTOS_TRAMPA = 6
PUNTOS_ERROR_SERVIDOR = 2

# Páginas públicas con id en la ruta: recorrer varios productos es navegar el catálogo,
# no un IDOR (no hay datos de otro usuario). La regla de IDOR no se aplica acá.
PUBLICAS_CON_ID = {"catalogo.detalle", "static"}

# Campos cuyo valor nunca se guarda (se reemplaza por ***).
CAMPO_SENSIBLE = re.compile(r"clave|pass|csrf|tarjeta|card|token|secret|cvv|cvc", re.I)
FORMULARIOS = {"application/x-www-form-urlencoded", "multipart/form-data"}
TIPOS_TEXTO = ("text/", "json", "javascript", "xml")

MAX_RUTA = 300
MAX_QUERY = 500
MAX_CUERPO = 500
MAX_UA = 200
MAX_PETICION_ANALIZADA = 64 * 1024   # cuerpos no-formulario más grandes no se leen
MAX_RESPUESTA = 200 * 1024           # respuestas más grandes no se analizan
MAX_ARCHIVO = 200 * 1024 * 1024      # al pasar 200 MB se rota a .1 (evita llenar el disco)


# --- Armar la línea ---------------------------------------------------------

def _es_trampa(ruta):
    return (ruta.rstrip("/") or "/").lower() in RUTAS_TRAMPA


def _pares_limpios(pares):
    """Texto 'campo=valor&...' legible, con los campos sensibles tapados."""
    return "&".join(f"{k}={'***' if CAMPO_SENSIBLE.search(k) else v}" for k, v in pares)


def _cuerpo_para_guardar():
    """Solo POST de formularios, sin campos sensibles, recortado."""
    if request.method != "POST" or request.mimetype not in FORMULARIOS:
        return None
    texto = _pares_limpios(request.form.items(multi=True))
    archivos = [f"[archivo {k}: {(a.filename or '')[:100]}]" for k, a in request.files.items(multi=True)]
    if archivos:
        texto = (texto + " " + " ".join(archivos)).strip()
    return texto[:MAX_CUERPO]


def _cuerpo_para_analizar():
    """Bytes del cuerpo para las reglas (no se guardan). Nunca lee cuerpos grandes."""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return b""
    if request.mimetype in FORMULARIOS:
        return urlencode(list(request.form.items(multi=True))).encode()
    largo = request.content_length
    if largo is None or largo > MAX_PETICION_ANALIZADA:
        return b""
    return request.get_data(cache=True)


def _cuerpo_respuesta(respuesta):
    """Texto de la respuesta solo si es texto/html/json y chica. Nunca archivos ni streams."""
    if respuesta.direct_passthrough or respuesta.is_streamed:
        return None
    tipo = respuesta.mimetype or ""
    if not any(t in tipo for t in TIPOS_TEXTO):
        return None
    largo = respuesta.content_length
    if largo is not None and largo > MAX_RESPUESTA:
        return None
    datos = respuesta.get_data()
    return datos if len(datos) <= MAX_RESPUESTA else None


def _etiquetas(respuesta, estado):
    hallazgos = []
    query = request.query_string.decode("latin-1")
    try:
        cuerpo = _cuerpo_para_analizar()
    except Exception:
        cuerpo = b""
    hallazgos += analizar_peticion(request.method, request.path, query, request.headers, cuerpo)

    datos = _cuerpo_respuesta(respuesta)
    if datos is not None:
        texto_peticion = f"{request.path}?{query}\n{cuerpo.decode('utf-8', errors='ignore')}"
        hallazgos += analizar_respuesta(texto_peticion, respuesta.status_code, respuesta.content_type or "", datos)

    # El login de la tienda responde 200 (con mensaje) cuando falla, y 429 al pasarse del límite.
    # Para las reglas de comportamiento eso cuenta como login fallido.
    codigo = respuesta.status_code
    if request.method == "POST" and request.endpoint == "auth.login" and codigo in (200, 429):
        codigo = 401
    with estado["lock"]:
        hallazgos += estado["comportamiento"].analizar(request.remote_addr or "?", request.method, request.path, codigo)

    if request.endpoint in PUBLICAS_CON_ID:
        hallazgos = [h for h in hallazgos if h["tipo"] != "idor"]

    etiquetas = [{"tipo": h["tipo"], "puntos": h["puntos"]} for h in hallazgos]
    if _es_trampa(request.path):
        etiquetas.append({"tipo": "trampa", "puntos": PUNTOS_TRAMPA})
    if respuesta.status_code >= 500:
        etiquetas.append({"tipo": "error_servidor", "puntos": PUNTOS_ERROR_SERVIDOR})
    return etiquetas


def _linea(respuesta, estado):
    inicio = g.get("registro_inicio")
    etiquetas = _etiquetas(respuesta, estado)
    entrada = {
        "hora": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "ip": request.remote_addr,
        "usuario_id": session.get("usuario_id"),
        "metodo": request.method,
        "ruta": request.path[:MAX_RUTA],
        "query": _pares_limpios(request.args.items(multi=True))[:MAX_QUERY],
        "status": respuesta.status_code,
        "ms": round((time.perf_counter() - inicio) * 1000, 1) if inicio else None,
        "ua": request.headers.get("User-Agent", "")[:MAX_UA],
        "etiquetas": etiquetas,
        "puntos": sum(e["puntos"] for e in etiquetas),
    }
    # Detrás de un proxy, remote_addr es el proxy: se guarda también X-Forwarded-For (puede ser falso).
    xff = request.headers.get("X-Forwarded-For")
    if xff:
        entrada["xff"] = xff[:100]
    try:
        cuerpo = _cuerpo_para_guardar()
    except Exception:
        cuerpo = None
    if cuerpo:
        entrada["cuerpo"] = cuerpo
    return json.dumps(entrada, ensure_ascii=False)


def _escribir(estado, linea):
    ruta = estado["archivo"]
    with estado["lock"]:
        try:
            if os.path.exists(ruta) and os.path.getsize(ruta) > MAX_ARCHIVO:
                os.replace(ruta, ruta + ".1")
            # 0o600: solo el usuario de la tienda puede leer el registro.
            fd = os.open(ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as archivo:
                archivo.write(linea + "\n")
        except OSError as error:
            if not estado["avisado"]:
                estado["avisado"] = True
                print(f"AVISO: no se pudo escribir el registro en {ruta}: {error}", file=sys.stderr)


# --- Ganchos de Flask -------------------------------------------------------

def _inicio():
    g.registro_inicio = time.perf_counter()


def _trampa():
    if _es_trampa(request.path):
        abort(404)  # el mismo 404 que cualquier página inexistente; se anota en _anotar


def _anotar(respuesta):
    try:
        estado = current_app.extensions["registro"]
        _escribir(estado, _linea(respuesta, estado))
    except Exception as error:  # el registro nunca rompe la respuesta
        try:
            print(f"AVISO: falló el registro de peticiones: {error!r}", file=sys.stderr)
        except Exception:
            pass
    return respuesta


def init_app(app):
    archivo = os.environ.get("REGISTRO_ARCHIVO") or os.path.join(app.instance_path, "registro.jsonl")
    app.config.setdefault("REGISTRO_ARCHIVO", archivo)
    app.extensions["registro"] = {
        "archivo": app.config["REGISTRO_ARCHIVO"],
        "comportamiento": Comportamiento(),
        "lock": threading.Lock(),
        "avisado": False,
    }
    # El reloj arranca primero, antes que cualquier otro before_request (CSRF, etc.).
    app.before_request_funcs.setdefault(None, []).insert(0, _inicio)
    app.before_request(_trampa)
    app.after_request(_anotar)
    app.cli.add_command(ataques_comando)


# --- Comando: flask --app tienda ataques -----------------------------------

def _leer(archivo):
    entradas = []
    for ruta in (archivo + ".1", archivo):
        if not os.path.exists(ruta):
            continue
        with open(ruta, encoding="utf-8", errors="replace") as f:
            for linea in f:
                try:
                    entradas.append(json.loads(linea))
                except ValueError:
                    continue
    return entradas


def _tipos(entrada):
    return sorted({e["tipo"] for e in entrada.get("etiquetas", [])})


def _hora_corta(hora):
    return (hora or "")[11:19] or "?"


def _fila(e):
    ruta = e.get("ruta", "")
    if e.get("query"):
        ruta += "?" + e["query"]
    usuario = e.get("usuario_id")
    texto = (
        f"  {_hora_corta(e.get('hora'))}  {e.get('ip', '?'):<15}  "
        f"u={usuario if usuario is not None else '-':<4} {e.get('metodo', '?'):<6} "
        f"{e.get('status', '?')}  {ruta[:70]}"
    )
    tipos = _tipos(e)
    if tipos:
        texto += f"   [{', '.join(tipos)}]"
    if e.get("cuerpo"):
        texto += f"\n{'':>14}cuerpo: {e['cuerpo'][:120]}"
    return texto


@click.command("ataques")
@click.option("--archivo", default=None, help="Archivo de registro (por defecto el de la tienda).")
@click.option("--ultimas", default=20, show_default=True, help="Cuántas peticiones con etiqueta mostrar.")
@click.option("--ip", default=None, help="Mostrar solo las peticiones de esta IP (todas, con o sin etiqueta).")
def ataques_comando(archivo, ultimas, ip):
    """Resumen de ataques a partir del registro de peticiones."""
    archivo = archivo or current_app.config["REGISTRO_ARCHIVO"]
    entradas = _leer(archivo)
    if not entradas:
        click.echo(f"No hay peticiones registradas en {archivo}.")
        return

    if ip:
        propias = [e for e in entradas if e.get("ip") == ip]
        click.echo(f"Peticiones de {ip}: {len(propias)} (se muestran las últimas {ultimas})\n")
        for e in propias[-ultimas:]:
            click.echo(_fila(e))
        return

    marcadas = [e for e in entradas if e.get("etiquetas")]
    click.echo(f"Registro: {archivo}")
    click.echo(f"Desde {entradas[0].get('hora')} hasta {entradas[-1].get('hora')}")
    click.echo(
        f"Peticiones: {len(entradas)}  |  con etiqueta: {len(marcadas)}  |  "
        f"IPs distintas: {len({e.get('ip') for e in entradas})}\n"
    )

    # IPs sospechosas: ordenadas por puntos acumulados.
    por_ip = defaultdict(lambda: {"total": 0, "marcadas": 0, "puntos": 0, "tipos": Counter(), "logins_fallidos": 0})
    for e in entradas:
        datos = por_ip[e.get("ip")]
        datos["total"] += 1
        if e.get("metodo") == "POST" and e.get("ruta") == "/login" and e.get("status") in (200, 429):
            datos["logins_fallidos"] += 1
        if e.get("etiquetas"):
            datos["marcadas"] += 1
            datos["puntos"] += e.get("puntos", 0)
            datos["tipos"].update(_tipos(e))
    sospechosas = sorted(((i, d) for i, d in por_ip.items() if d["puntos"] > 0), key=lambda x: -x[1]["puntos"])
    click.echo("== IPs sospechosas (por puntos) ==")
    if not sospechosas:
        click.echo("  (ninguna)")
    for i, d in sospechosas[:10]:
        tipos = ", ".join(f"{t}x{n}" for t, n in d["tipos"].most_common())
        click.echo(
            f"  {i or '?':<15}  {d['puntos']:>5} pts  {d['marcadas']}/{d['total']} peticiones marcadas  "
            f"logins fallidos: {d['logins_fallidos']}\n{'':>19}{tipos}"
        )

    # Conteo por tipo de ataque (cada petición cuenta una vez por tipo).
    conteo = Counter(t for e in marcadas for t in _tipos(e))
    click.echo("\n== Ataques por tipo ==")
    for tipo, n in conteo.most_common():
        info = CATALOGO.get(tipo, {})
        click.echo(f"  {n:>5}  {tipo:<16} {info.get('gravedad', ''):<8} {info.get('nombre', '')}")

    click.echo(f"\n== Últimas {ultimas} peticiones con etiqueta ==")
    for e in marcadas[-ultimas:]:
        click.echo(_fila(e))
    click.echo("\nPara ver todo lo que hizo una IP:  flask --app tienda ataques --ip <IP>")
