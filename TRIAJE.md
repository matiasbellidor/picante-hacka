# TRIAJE: qué hacer a las 17 hs con los hallazgos de Faraday

Faraday nos ataca de 14 a 17 hs. A las 17 hs nos da una lista de **hallazgos** (fallas que encontró).
Hay que arreglarlos **rápido** y **de más grave a menos grave**. Este papel dice cómo, paso a paso.

Regla de oro: **una falla = una prueba = una rama = un PR.** No mezclar dos fallas en el mismo PR.

---

## 0. Antes de empezar (5 minutos, una sola vez)

Todo se corre desde la carpeta del repo, con el entorno de Python activado (el mismo con el que corrés `pytest`).

```bash
git checkout main && git pull           # código al día
pytest -q                               # tiene que dar todo en verde ANTES de tocar nada
```

Mirar qué pasó durante el ataque (el registro de producción está en `~/tienda-online/registro.jsonl`):

```bash
# Resumen corto: totales, tipos de ataque, top 10 IPs, top 10 rutas, errores 500
flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --resumen

# Solo desde que empezó Faraday
flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --resumen --desde 14:00

# Todo lo que hizo una IP (sale del resumen)
flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --ip 181.45.201.96

# Guardar el resumen como evidencia para la demo
flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --resumen --desde 14:00 > evidencia-ataque.txt
```

- Si una IP sale con `*` (ej. `181.45.201.96*`): la tienda la vio como `127.0.0.1` porque está detrás del túnel,
  y la IP real se sacó del header X-Forwarded-For.
- **Los errores 500 del resumen son lo primero que hay que mirar**: ahí la tienda se rompió.

---

## 1. Leer cada hallazgo

De cada hallazgo de Faraday anotá en una línea (en una hoja o en el chat del equipo):

| Dato | Ejemplo |
|---|---|
| Nombre | "SQL Injection en login" |
| Gravedad | Critical / High / Medium / Low / Info |
| Ruta | `POST /login` |
| Campo o parámetro | `email` |
| Cómo lo hicieron (payload) | `' OR 1=1--` |
| Qué lograron | "entrar sin contraseña" |

Si no entendés qué lograron, buscá la ruta en el resumen (`--ip` de Faraday) y mirá las líneas de esa hora.

## 2. Ordenar por gravedad

Ordená la lista así y trabajá **de arriba hacia abajo**:

| Orden | Gravedad de Faraday | En español | Ejemplos |
|---|---|---|---|
| 1 | Critical | Crítica | Entrar sin clave, ver datos de otro cliente, comprar gratis, volverse admin |
| 2 | High | Alta | XSS guardado, subir archivos peligrosos, robar la sesión |
| 3 | Medium | Media | CSRF, falta de límite de intentos, errores 500 |
| 4 | Low | Baja | Headers que faltan, mensajes que dan pistas |
| 5 | Info | Informativa | Versiones, cosas sin riesgo real: **dejar para el final** |

Si dos tienen la misma gravedad: primero el que se arregla más rápido.
Repartir: cada persona toma UN hallazgo por vez y avisa "tomo el #3".

## 3. Reproducirlo (ver que es real)

Repetí lo que hizo Faraday **en tu compu**, no en producción:

```bash
PAGO_SIMULADO=1 flask --app tienda run --debug     # abrir http://127.0.0.1:5000
```

Probá el mismo payload en la misma ruta. Si no pasa nada, puede ser que ya esté arreglado:
igual escribí la prueba (paso 4) para demostrarlo.

## 4. Escribir PRIMERO una prueba que falle

Crear un archivo `tests/test_faraday.py` (o agregar ahí). Una prueba por hallazgo.
Las ayudas (`login`, `post`, `agregar`, `checkout`, `consultar`, clientes `cliente_a`, `cliente_b`, `admin`, `anon`)
están en `tests/conftest.py`. Ejemplo:

```python
from conftest import CLAVE, comprar, logueado, login


def test_faraday_1_login_con_sqli_no_entra(anon):
    # Hallazgo #1 de Faraday: "' OR 1=1--" en el email dejaba entrar.
    login(anon, "' OR 1=1--", CLAVE)
    assert not logueado(anon)          # no tiene que quedar logueado


def test_faraday_2_cliente_a_no_ve_pedido_de_b(app, cliente_a, cliente_b):
    # Hallazgo #2: IDOR en /pedidos/<id>.
    pedido_de_b = comprar(cliente_b, app)
    assert cliente_a.get(f"/pedidos/{pedido_de_b}").status_code == 404
```

Correr solo esa prueba y **ver que falla** (rojo). Si no falla, la prueba no prueba la falla: rehacerla.

```bash
pytest -q tests/test_faraday.py -k faraday_1
```

## 5. Arreglar

Buscá en la tabla de abajo dónde mirar. Cambio **chico**, solo lo necesario.
Volvé a correr la prueba: tiene que pasar (verde).

## 6. Correr TODAS las pruebas

```bash
pytest -q
```

Tiene que dar todo verde. Si algo más se rompió, arreglalo antes de seguir.

## 7. Rama + PR

```bash
git checkout main && git pull
git checkout -b fix/faraday-1-sqli-login          # un nombre corto por hallazgo
git add tests/test_faraday.py tienda/auth.py      # solo los archivos que tocaste
git commit -m "Arregla hallazgo 1 de Faraday: inyección SQL en el login"
git push -u origin fix/faraday-1-sqli-login
gh pr create --fill --base main
```

En el PR escribí 3 líneas: **qué era la falla, cómo se cerró, qué prueba lo demuestra.**
Esto mismo se usa en la demo (ver GUIA_PRUEBAS.md, sección 6).

Después: volvé al paso 1 con el siguiente hallazgo.

---

## Tabla: tipo de falla → dónde mirar → arreglo típico

| Tipo de falla | Dónde mirar en nuestro código | Arreglo típico |
|---|---|---|
| **SQLi** (inyección SQL) | Todos los `execute(` en `tienda/*.py` (`auth.py`, `catalogo.py`, `carrito.py`, `pedidos.py`, `admin.py`, `perfil.py`, `resenas.py`, `db.py`). Buscar: `grep -n "execute(f\|execute(.*%\|execute(.*+" tienda/*.py` | Siempre `?` en el SQL y los valores aparte: `db.execute("... WHERE id = ?", (id,))`. Nunca armar el SQL con `f"..."`, `+` o `%`. |
| **XSS** (meter JavaScript) | Plantillas en `tienda/templates/` (buscar `|safe`, `Markup`, `autoescape false`). Textos que escribe el usuario: reseñas (`resenas.py`), perfil (`perfil.py`), productos (`admin.py`). Header CSP en `seguridad.py` → `_headers`. | No usar `|safe` con datos del usuario. Dejar que Jinja escape. No aflojar la CSP (`script-src 'self'`). Limpiar el texto con `texto_limpio` de `seguridad.py`. |
| **CSRF** (otra página hace acciones por el usuario) | `seguridad.py` → `_revisar_csrf` y `RUTAS_SIN_CSRF`. Formularios en `templates/` (cada `<form method="post">` tiene que tener `{{ csrf_input() }}`). | Todo POST lleva el token. No agregar rutas a `RUTAS_SIN_CSRF`. Nunca cambiar datos con GET. Cookie con `SameSite=Lax` (`__init__.py`). |
| **IDOR** (ver o tocar cosas de otro cliente) | `pedidos.py` (`/pedidos/<id>`, `/cancelar`, `/pagar`), `resenas.py` (`/borrar/<id>`), `perfil.py`, `admin.py` (que todo tenga `@admin_requerido`). | En cada consulta agregar el dueño: `WHERE id = ? AND usuario_id = ?` con el usuario de la sesión. Si no es suyo: `abort(404)`. Probar con `cliente_a` y `cliente_b`. |
| **Precio / cupón** (pagar menos) | `carrito.py` → `calcular_totales`, `cupon_valido`, `/agregar`, `/actualizar`; `pedidos.py` → `/checkout`, `/webhook-pago`, `/pagar-simulado`. | El precio SIEMPRE sale de la base, nunca del formulario. Cantidad entera, mayor a 0 y con máximo. Cupón: un uso por cliente, que no se pueda aplicar dos veces ni dar total negativo. Verificar la firma del webhook. |
| **Subida de archivos** | `admin.py` → `_validar_imagen`, `_guardar_imagen`, `_borrar_imagen`. Límite de tamaño `MAX_CONTENT_LENGTH` en `__init__.py`. Carpeta `static/subidas`. | Solo JPG/PNG/WEBP revisando el contenido (no el nombre). Nombre al azar generado por nosotros. Nunca usar el nombre que manda el usuario. Nunca aceptar SVG ni HTML. |
| **Sesión / cookies** | `__init__.py` (`SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE`, `SESSION_COOKIE_SECURE`, `PERMANENT_SESSION_LIFETIME`, `SECRET_KEY`). `seguridad.py` → `iniciar_sesion`, `cerrar_sesion`. | En producción `COOKIE_SEGURA=1` y `SECRET_KEY` larga y secreta. Al iniciar sesión, sesión nueva. Al salir, la cookie vieja tiene que dejar de servir. |
| **Headers** (faltan headers de seguridad) | `seguridad.py` → `_headers` (CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, HSTS, Cache-Control). | Agregar o corregir el header ahí: se aplica a todas las páginas. HSTS solo sale con `COOKIE_SEGURA=1`. |
| **Rate limit** (probar miles de claves) | `seguridad.py` → `demasiados_intentos`, `anotar_fallo`. `auth.py` → login y registro (constantes `LOGIN_*`, `REGISTROS_POR_HORA`). IP real: variable `PROXIES` en `__init__.py`. | Limitar por IP **y** por cuenta, responder 429. Detrás del túnel poner `PROXIES=1`: si no, todos los clientes parecen la misma IP (`127.0.0.1`). |
| **Errores 500 / fuga de info** | El resumen (`--resumen`, sección "Errores 500"). Manejo de errores en `__init__.py` (`errorhandler`). Logs en `~/tienda-online/gunicorn.log`. | Validar la entrada antes de usarla (números, largos, campos vacíos) y responder 400/404, no 500. Nunca `--debug` en producción. Nunca mostrar tracebacks, SQL ni secretos en la página. |

---

## Ayuda rápida

| Quiero... | Comando |
|---|---|
| Ver el resumen del ataque | `flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --resumen --desde 14:00` |
| Ver qué hizo una IP | `flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --ip <IP>` |
| Ver las últimas 50 peticiones con ataque | `flask --app tienda ataques --archivo ~/tienda-online/registro.jsonl --ultimas 50` |
| Ver los errores del servidor | `tail -n 100 ~/tienda-online/gunicorn.log` |
| Correr una sola prueba | `pytest -q tests/test_faraday.py -k <nombre>` |
| Correr todas las pruebas | `pytest -q` |
| Buscar algo en el código | `grep -rn "texto" tienda/` |
| Levantar la tienda local | `PAGO_SIMULADO=1 flask --app tienda run --debug` |

Si te trabás más de 15 minutos con un hallazgo: avisá, pasalo a otra persona y tomá el siguiente.
