# Picante · Tienda “Anti-Hackers”

Tienda online en Flask con defensa activa. Un proxy propio, **el portero**, revisa cada visita. Si detecta un ataque claro, lo desvía a una copia de la tienda con datos inventados. Ahí registra lo que hace el atacante y cada intento se convierte en una prueba automática contra la tienda real.

| Ficha | Detalle |
|---|---|
| **Contexto** | Picanthon 2026, hackathon de seguridad web de Picante (diciembre de 2026) |
| **Desafío** | Construir una tienda con 10 funciones obligatorias que después ataca Faraday, la auditoría ofensiva de la competencia |
| **Stack** | Python 3.11+ · Flask · SQLite · gunicorn · Docker |
| **Componentes** | Tienda real · Portero (proxy WSGI) · Tienda copia con datos falsos · Pruebas generadas desde ataques |
| **Calidad** | 361 pruebas automatizadas con pytest |
| **Auditoría externa** | 16 hallazgos de Faraday: 15 cubiertos por una prueba que pasa y 1 recomendación operativa |

---

## Índice

1. [Resumen ejecutivo](#1-resumen-ejecutivo)
2. [Arquitectura](#2-arquitectura)
3. [Flujo de trabajo](#3-flujo-de-trabajo)
4. [Cómo decide el portero](#4-cómo-decide-el-portero)
5. [Funciones de la tienda y controles](#5-funciones-de-la-tienda-y-controles)
6. [Cobertura del OWASP Top 10](#6-cobertura-del-owasp-top-10)
7. [Respuesta al pentest de Faraday](#7-respuesta-al-pentest-de-faraday)
8. [Estrategia de pruebas](#8-estrategia-de-pruebas)
9. [Puesta en marcha](#9-puesta-en-marcha)
10. [Operación y despliegue](#10-operación-y-despliegue)
11. [Configuración](#11-configuración)
12. [Estructura del repositorio](#12-estructura-del-repositorio)
13. [Ética y tratamiento de datos](#13-ética-y-tratamiento-de-datos)
14. [Limitaciones conocidas](#14-limitaciones-conocidas)
15. [Documentación relacionada y equipo](#15-documentación-relacionada-y-equipo)

---

## 1. Resumen ejecutivo

**El problema.** Un firewall de aplicación (WAF) típico espera al atacante en la puerta y lo bloquea. Pero no ve las fallas de lógica de una tienda, como cambiar un precio, usar un cupón dos veces o ver el pedido de otra persona. Tampoco corrige el código: cuando bloquea, el primer golpe ya pasó y la falla sigue ahí.

**La solución.** Tres capas que trabajan juntas:

1. **Una tienda segura por diseño.** Cada una de las 10 funciones valida en el servidor lo que no puede venir del navegador: dueño del pedido, precio, rol, estado de pago.
2. **El portero.** Un proxy delante de la tienda que desvía los ataques claros a una copia idéntica con datos falsos y canarios. El atacante sigue trabajando sin saber que está en la copia, y todo lo que hace queda registrado.
3. **Un ciclo de pruebas.** Cada ataque registrado se convierte en un test que lo repite contra una tienda real nueva. Un arreglo vale solo si el ataque falla y la compra normal sigue funcionando.

**Resultados.**

- Los 16 hallazgos del pentest de Faraday tienen respuesta. 15 están cubiertos por una prueba automática que pasa. El restante es una recomendación operativa: no reutilizar la clave del administrador.
- 361 pruebas automatizadas en `tests/`, sin servicios externos. En Windows pasan 356: las otras 5 levantan gunicorn o revisan permisos de archivo, y solo corren en Linux o macOS.
- El equipo repitió el registro real del ataque de Faraday con el portero en modo sombra. Habría desviado **11 de 12 ataques exitosos sin desviar a ningún jurado**. Fue una repetición del registro guardado, no un ataque en vivo (ver [DEMO.md](DEMO.md)).
- La causa raíz de casi todos los hallazgos fue el *deployment drift*: los arreglos estaban en `main`, pero la tienda online seguía con una versión vieja. Se resolvió con un script de publicación y un verificador del despliegue ([sección 10](#10-operación-y-despliegue)).

---

## 2. Arquitectura

![Recorrido de una visita: el visitante entra por el portero, que manda lo normal a la tienda real y los ataques claros a la tienda copia](docs/img/recorrido-de-una-visita.png)

| Componente | Responsabilidad | Ubicación |
|---|---|---|
| **Tienda** | App Flask con 7 módulos (autenticación, catálogo, carrito, pedidos, perfil, reseñas y administración) sobre SQLite | `tienda/` |
| **Portero** | Proxy WSGI hecho solo con la biblioteca estándar. Recibe cada pedido, decide su destino, lo reenvía y lo registra | `portero/portero.py` |
| **Reglas de decisión** | Qué señales alcanzan para desviar y cuáles solo se anotan | `portero/reglas.py`, `tienda/reglas_vigia.py` |
| **Política** | Modo sombra o activo, marcas por IP + navegador y puntaje de sospecha | `portero/politica.py` |
| **Detector de enumeración** | Recorrido de ids o acumulación de 404 en una ventana deslizante de 60 s | `portero/enumeracion.py` |
| **Tienda copia** | El mismo código de la tienda, sembrado con clientes, pedidos y reseñas inventados, más canarios | `portero/datos_falsos.py`, `portero/canarios.py` |
| **Registro interno** | Una línea JSON por pedido, con etiquetas de ataque y sin secretos | `tienda/registro.py` |
| **Oráculos** | Nueve invariantes que la base tiene que cumplir pase lo que pase | `tienda/oraculos.py` |
| **Verificador de despliegue** | Chequeos de solo lectura contra la tienda publicada | `scripts/verificar_despliegue.py` |

**Puertos en el entorno local** (`portero/levantar.sh`): portero en `:9000`, tienda real en `:9001` y tienda copia en `:9002`, todos en `127.0.0.1`. En producción, la tienda corre con gunicorn en `127.0.0.1:8000` detrás del proxy de la plataforma.

---

## 3. Flujo de trabajo

### 3.1 Recorrido de una visita

1. **Entrada.** Todo el tráfico llega al portero. Nadie habla directo con la tienda.
2. **Identificación.** El visitante se identifica por **IP + navegador**, nunca por la IP sola: en una red compartida, marcar a un atacante no puede arrastrar a quien está al lado. Se descartan los headers `X-Forwarded-*` que manda el visitante, salvo detrás de un proxy propio declarado.
3. **Análisis.** Se revisan la ruta, los parámetros y el formulario con las reglas del Vigía. Contraseñas, CSRF y cookies no se analizan, así una clave como `Hola'#2026` no desvía a nadie.
4. **Decisión.**
   - **Señal segura** (inyección SQL, XSS, `../`, rutas trampa, escáner conocido, id gigante): el pedido va a la copia y el visitante queda marcado por 30 minutos.
   - **Señal dudosa** (un pedido ajeno, una cantidad negativa, `rol=admin`): se anota con puntaje y el pedido va a la tienda real.
   - **Ante la duda, a la real.**
5. **Reenvío.** Se conservan método, ruta, query, cuerpo, headers y cookies. Si la tienda elegida no responde, el visitante recibe un error genérico 502. A un atacante marcado nunca se lo manda a la real "por las dudas".
6. **Registro.** Cada decisión queda en `portero/decisiones.jsonl`. El formulario se guarda solo si fue a la copia, y siempre sin campos secretos.

### 3.2 Ciclo de defensa

![Ciclo de defensa en cinco pasos: detectar y desviar, registrar, convertir en prueba, corregir y publicar y verificar](docs/img/ciclo-de-defensa.png)

| Paso | Qué ocurre | Herramienta |
|---|---|---|
| 1. Detectar y desviar | El portero manda el ataque a la copia y marca al visitante | `portero/portero.py`, `portero/reglas.py` |
| 2. Registrar | La copia graba cada paso del atacante. Si un dato que solo existe en la copia llega a la tienda real, se anota como `canario_robado` | `portero/canarios.py` |
| 3. Convertir en prueba | Cada ataque único pasa a ser un test que lo repite contra una tienda real nueva. Verifica que no haya error 500, que no se filtre nada y que el ataque no vuelva sin escapar | `python -m portero.generar_pruebas` |
| 4. Corregir | Se arregla el código. El ataque tiene que fallar y la compra normal tiene que seguir funcionando | `pytest -q tests` |
| 5. Publicar y verificar | Se publica un commit exacto y se comprueba en el sitio en vivo. Si la verificación falla, no está publicado | `scripts/actualizar_produccion.sh`, `scripts/verificar_despliegue.py` |

Para el informe, `python -m portero.informe` arma una tabla con una fila por ataque único: hora, IP parcial, qué intentó, categoría OWASP, prueba generada, resultado contra la real y qué lo frena en el código.

### 3.3 Caso real: la sesión que sobrevivía al logout

Este caso muestra el ciclo completo con una falla que encontró el propio equipo.

| Etapa | Detalle |
|---|---|
| **Ataque** | Se guarda una copia de la cookie de sesión, el usuario cierra sesión y la cookie vieja se usa en otra sesión. `/perfil` respondía 200 con los datos de la cuenta |
| **Causa** | Flask firma la sesión en una cookie del lado del cliente. `session.clear()` borra la cookie del navegador, pero no invalida una copia guardada antes |
| **Arreglo** | Un contador `ver_sesion` por usuario. El login lo guarda en la cookie firmada, el logout lo incrementa en la base y cada pedido compara los dos valores |
| **Prueba** | `tests/test_auditoria.py::test_logout_anula_la_cookie_copiada` repite el ataque. Falla con el código anterior (`9c4fb63`) y pasa con el actual |
| **Sin regresiones** | La compra normal (login, carrito, cupón, pago y pedido) sigue igual para un usuario real |

El guion completo de la demo y las preguntas del jurado están en [DEMO.md](DEMO.md). La reproducción automatizada está en `demo/`.

---

## 4. Cómo decide el portero

| Señal | Ejemplos | Acción |
|---|---|---|
| Rutas trampa y archivos sensibles | `/.env`, `/.git/config`, `/backup`, `/phpmyadmin` | Desvía y marca |
| Inyección y recorrido de directorios | `' OR 1=1--`, `union select`, `<script>`, `../` | Desvía y marca |
| Herramientas de ataque en el User-Agent | sqlmap, nikto, nuclei | Desvía y marca |
| Id numérico de 10 dígitos o más | `/pedidos/12345678901` | Desvía y marca |
| Enumeración | 8 ids distintos de `/pedidos/<n>` o `/admin/...`, o 15 respuestas 404, en 60 segundos | Marca en modo activo; en modo sombra solo se anota |
| Señales dudosas | Pedido ajeno puntual, cantidad negativa, `rol=admin`, webhook sin firma, `X-Forwarded-For` puesto por el cliente | Solo suma puntaje y se anota |

**Salvaguardas contra falsos positivos:**

- **Modo sombra por defecto.** El portero decide igual y anota lo que *habría* hecho, pero manda todo a la tienda real. Para desviar hay que encender `PORTERO_MODO=activo`.
- **Lista blanca.** Las IPs o redes de `PORTERO_LISTA_BLANCA` nunca se desvían ni se marcan.
- **Marcas que vencen.** Una marca dura 30 minutos y se renueva solo si el visitante sigue atacando.
- **Texto libre tolerante.** En reseñas, nombre y dirección, la inyección SQL cuenta solo con señales fuertes. "Muy bueno 'de verdad' -- 10 puntos" no desvía.
- **Navegación normal excluida.** Recorrer el catálogo (`/productos/<n>`) no cuenta como enumeración, ni los 404 que pide el navegador solo (`/favicon.ico`, `/.well-known/...`).

Detalle completo de reglas, variables y pruebas del portero: [portero/README.md](portero/README.md).

---

## 5. Funciones de la tienda y controles

| # | Función | Controles principales |
|---|---|---|
| 1 | Registro, login y logout | Contraseña de 10 a 128 caracteres. Máximo 5 intentos fallidos en 5 minutos (después, 429). El logout invalida la sesión en el servidor |
| 2 | Catálogo con búsqueda | Consultas parametrizadas y escape automático de plantillas |
| 3 | Detalle de producto | Un id inexistente o gigante devuelve 404, nunca un error interno |
| 4 | Carrito | El precio sale siempre de la base. Tope de 20 unidades por pedido |
| 5 | Cupón de descuento | Un uso por usuario, validado en el servidor |
| 6 | Checkout con pago en sandbox | La orden pasa a "pagada" solo con un aviso de la pasarela firmado con HMAC-SHA256 y con el monto correcto. El pago simulado viene apagado. Un pedido sin pagar vence a los 15 minutos y devuelve el stock |
| 7 | Mis pedidos | Cada pedido se valida contra el dueño de la sesión |
| 8 | Perfil con dirección de envío | Se ignora el campo `rol` que mande el cliente. Hay un botón "Cerrar todas mis sesiones" y cambiar la contraseña cierra las demás |
| 9 | Reseñas | Texto escapado. Solo puede reseñar quien tiene un pedido pagado con ese producto |
| 10 | Panel de administración | Requiere sesión de administrador, que vence a los 30 minutos sin actividad. Las imágenes se validan enteras (JPEG, PNG o WEBP; sin SVG ni `<script>` incrustado) y pesan hasta 3 MB |

**En toda la tienda:**

- Protección CSRF en todos los formularios.
- Headers de seguridad: CSP, X-Frame-Options, X-Content-Type-Options, Permissions-Policy y HSTS con HTTPS.
- Cookies `HttpOnly` y `SameSite`, y `Secure` en producción.
- Errores genéricos, sin trazas.
- Métodos HTTP limitados a GET, HEAD, POST y OPTIONS.
- La tienda no arranca en producción sin secretos fijos.

---

## 6. Cobertura del OWASP Top 10

| Riesgo | Cómo se mitiga | Prueba automática |
|---|---|---|
| A01 Control de acceso roto | Cada pedido y reseña se valida contra el dueño de la sesión; el campo `rol` del cliente se ignora; el panel exige sesión de administrador | `tests/test_seguridad.py::test_b_no_ve_ni_paga_el_pedido_de_a`, `::test_perfil_ignora_el_campo_rol`, `::test_cliente_no_entra_al_admin` |
| A02 Fallas criptográficas | Cookies firmadas, `HttpOnly` y `SameSite`; `COOKIE_SEGURA=1` fuerza HTTPS y HSTS; las claves nunca llegan a los registros | `tests/test_seguridad.py::test_cookie_de_sesion_httponly_y_samesite`, `tests/test_auditoria.py::test_hsts_con_cookie_segura` |
| A03 Inyección (SQL y XSS) | Consultas parametrizadas y escape automático; además, el portero desvía la inyección evidente | `tests/test_seguridad.py::test_sqli_en_busqueda_no_devuelve_filas_de_mas`, `::test_xss_en_resena_se_escapa`, `tests/test_portero.py::test_ataque_seguro_se_desvia` |
| A04 Diseño inseguro | Tope de unidades por pedido, vencimiento de pedidos antes de cualquier pago y cupones de un solo uso | `tests/test_faraday.py::test_faraday_8_tope_de_unidades_tambien_en_el_checkout`, `tests/test_seguridad.py::test_cupon_no_se_puede_reutilizar` |
| A05 Configuración incorrecta | Headers de seguridad, errores genéricos y arranque bloqueado sin secretos | `tests/test_seguridad.py::test_headers_de_seguridad`, `::test_error_500_es_generico`, `tests/test_endurecer.py::test_produccion_no_arranca_sin_secretos` |
| A06 Componentes vulnerables | Informe de Faraday revisado y cerrado en el código, no solo en la versión publicada | [RESPUESTA_FARADAY.md](RESPUESTA_FARADAY.md), `tests/test_faraday.py` |
| A07 Identificación y autenticación | Límite de intentos, contraseña mínima de 10 caracteres, vencimiento de la sesión de administrador y cierre de todas las sesiones | `tests/test_seguridad.py::test_fuerza_bruta_en_login_da_429`, `tests/test_refuerzo.py::test_registro_rechaza_contrasenas_de_menos_de_10`, `::test_admin_vence_a_los_30_minutos_sin_actividad` |
| A08 Integridad de datos | El webhook de pago exige una firma válida y no confía en el monto del cliente; el precio sale siempre de la base | `tests/test_seguridad.py::test_webhook_sin_firma_o_con_firma_mala_da_400`, `::test_precio_mandado_por_el_cliente_se_ignora` |
| A09 Registro y monitoreo | El portero anota cada visita y detecta enumeración en una ventana deslizante; panel en vivo en la terminal | `tests/test_portero_enumeracion.py::test_enumerar_pedidos_en_activo_marca_y_lo_siguiente_va_a_la_copia`, `tests/test_portero_panel.py::test_resumen_cuenta_visitas_destinos_y_ataques` |
| A10 SSRF y falsificación de proxy | El portero no reenvía URLs absolutas, no redirige a hosts internos y no le cree a `X-Forwarded-*` del visitante | `tests/test_portero_seguridad.py::test_url_absoluta_en_la_linea_no_sale_a_otro_host`, `tests/test_portero.py::test_x_forwarded_for_falso_no_sirve_para_esquivar` |

---

## 7. Respuesta al pentest de Faraday

| Gravedad | Hallazgos | Estado |
|---|---|---|
| Crítica | 1 | Cerrado, con prueba |
| Alta | 8 | Cerrados, con prueba |
| Media | 3 | Cerrados, con prueba |
| Baja | 2 | 1 cerrado con prueba; 1 recomendación operativa (no reutilizar la clave del administrador) |
| Informativa | 2 | Cerrados, con prueba |

**Cambios principales:**

- **Pedidos vencidos.** Antes de confirmar cualquier pago se cancelan los pedidos de más de 15 minutos y se devuelve su stock.
- **Tope por pedido.** Un pedido no puede superar las 20 unidades en total, así nadie se lleva el stock de varios productos a la vez.
- **Imágenes del panel.** Se valida el archivo completo, del principio al final, y se rechaza el que trae código incrustado.
- **Sesiones.** Las cookies de cliente y de administrador dejan de servir después del logout.

Detalle por hallazgo: [RESPUESTA_FARADAY.md](RESPUESTA_FARADAY.md). Verificación prueba por prueba: [docs/CHEQUEO_FARADAY.md](docs/CHEQUEO_FARADAY.md).

---

## 8. Estrategia de pruebas

La suite tiene 361 pruebas y no usa servicios externos: cada prueba levanta una tienda nueva con su propia base.

| Técnica | Qué garantiza | Dónde |
|---|---|---|
| Oráculo de fuga | Ninguna respuesta trae hashes de contraseñas, secretos ni trazas de error. Se revisan todas las respuestas, no solo las de la prueba | `tests/conftest.py` |
| Oráculo de dueño | Cada usuario de prueba tiene un dato único plantado. Si aparece en la respuesta de otro usuario, hay una fuga | `tests/conftest.py` |
| Invariantes de la base | Nueve reglas que nunca pueden romperse: totales correctos, stock no negativo y conservado, un cupón por usuario, ningún pago fuera del flujo permitido, roles válidos | `tienda/oraculos.py`, `tests/test_oraculos.py`, `tests/test_invariantes_azar.py` |
| Fuzzing | Rutas y reglas de detección con entradas generadas, incluyendo expresiones regulares que podrían colgarse | `tests/test_fuzz_rutas.py`, `tests/test_fuzz_reglas.py` |
| Equipo rojo y lógica de negocio | Cupón repetido, precio desde el navegador, pedidos ajenos y condiciones de carrera (el mismo cupón y el último stock pedidos a la vez, una reseña doble) | `tests/test_equipo_rojo.py`, `tests/test_negocio.py`, `tests/test_seguridad.py`, `tests/test_oraculos.py` |
| Regresión de Faraday | Una prueba por hallazgo del pentest | `tests/test_faraday.py` |
| Portero | Desvío, modo sombra, enumeración, canarios, panel y fallas del propio proxy | `tests/test_portero*.py` |
| Pruebas desde ataques | Ataques reales grabados en la copia, repetidos contra la tienda real | `tests/test_desde_ataques.py` |

`tienda/oraculos.py` también funciona como comando para auditar una base después de un ataque:

```bash
flask --app tienda oraculos --db instance/tienda.db --registro instance/registro.jsonl
```

---

## 9. Puesta en marcha

**Requisitos:** Python 3.11 o superior. Para el portero y gunicorn hace falta Linux o macOS, porque gunicorn no corre en Windows.

### Tienda en desarrollo

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
flask --app tienda init-db                       # 10 productos y el cupón BIENVENIDA10
flask --app tienda crear-admin admin@tienda.com   # pide la contraseña por teclado
PAGO_SIMULADO=1 flask --app tienda run --debug    # http://127.0.0.1:5000
```

`PAGO_SIMULADO=1` enciende la pasarela de prueba. Sin esa variable, la pasarela queda apagada.

### Pruebas

```bash
pytest -q tests
```

### Tienda real, copia y portero

```bash
PORTERO_LISTA_BLANCA="1.2.3.4,10.0.0.0/8" bash portero/levantar.sh
```

Levanta los tres procesos en `127.0.0.1` (portero `:9000`, real `:9001`, copia `:9002`). `Ctrl+C` los apaga.

### Demos

```bash
bash portero/demo.sh       # cliente normal y atacante pasando por el portero
bash demo/correr_demo.sh   # ataque de la cookie copiada: antes y después del arreglo
```

### Producción

```bash
SECRET_KEY=... PAGO_SECRETO=... COOKIE_SEGURA=1 PROXIES=1 gunicorn --config gunicorn.conf.py "tienda:create_app()"
```

O con Docker. La imagen usa `python:3.12-slim` y corre con un usuario sin privilegios:

```bash
docker build -t tienda .
docker run -p 8000:8000 -e SECRET_KEY=... -e PAGO_SECRETO=... -v tienda-datos:/data tienda
```

Nunca usar `--debug` en producción.

---

## 10. Operación y despliegue

**Regla:** después de cada actualización se verifica. Si la verificación no pasó, la versión no está publicada.

```bash
scripts/actualizar_produccion.sh            # publica origin/main
scripts/actualizar_produccion.sh mi-rama    # o una rama o un commit
```

El script:

1. copia exactamente ese commit, sin `.git`, sin la base y sin secretos;
2. respalda la base;
3. reinicia gunicorn con los secretos;
4. anota el commit publicado;
5. corre el verificador.

El verificador solo hace pedidos GET, así que es seguro correrlo contra producción:

```bash
python3 scripts/verificar_despliegue.py https://link-de-la-tienda
```

| Chequeo | Versión vieja | Versión correcta |
|---|---|---|
| `/productos/99999999999999999999` | 500 | 404 |
| Headers de seguridad | Faltan | Presentes |
| Cookie de sesión | Sin `HttpOnly` ni `SameSite` | Con `HttpOnly` y `SameSite` (y `Secure` con HTTPS) |
| `/pedidos/1/pagar-simulado` sin login | 200 | Nunca 200 |
| `/.env` y `/.git/config` | Podían filtrarse | 404 |

**Monitoreo:**

| Comando | Para qué |
|---|---|
| `python -m portero.estado --seguir` | Panel en vivo: visitas, destino, IPs marcadas y últimos ataques |
| `flask --app tienda ataques --resumen` | Resumen del registro interno de la tienda |
| `python -m portero.canarios buscar <archivo>` | Busca canarios de la copia en un registro (0 = limpio, 3 = alerta) |
| `python -m portero.informe` | Informe de ataques con categoría OWASP y prueba generada |

Detalle de la publicación detrás del portero: [portero/PUBLICAR.md](portero/PUBLICAR.md) y [DESPLIEGUE.md](DESPLIEGUE.md).

---

## 11. Configuración

**Tienda**

| Variable | Uso | Por defecto |
|---|---|---|
| `SECRET_KEY` | Firma de las cookies de sesión. Obligatoria en producción | Al azar en cada arranque |
| `PAGO_SECRETO` | Firma de los avisos de la pasarela de pago. Obligatoria en producción | Al azar en cada arranque |
| `PAGO_SIMULADO` | `1` enciende la pasarela de prueba | Apagada |
| `COOKIE_SEGURA` | `1` exige HTTPS en la cookie y agrega HSTS | Apagada |
| `PROXIES` | Cuántos proxies propios hay delante de la tienda | `0` |
| `DATABASE` | Ruta de la base SQLite | `instance/tienda.db` |
| `REGISTRO_ARCHIVO` | Registro interno de pedidos | `instance/registro.jsonl` |

**Portero** (principales; lista completa en [portero/README.md](portero/README.md))

| Variable | Uso | Por defecto |
|---|---|---|
| `PORTERO_MODO` | `sombra` (anota, no desvía) o `activo` (desvía) | `sombra` |
| `PORTERO_LISTA_BLANCA` | IPs o redes que nunca se desvían | Vacía |
| `PORTERO_PROXIES` | Cuántos proxies hay delante del portero. Detrás de un túnel tiene que ser `1` | `0` |
| `PORTERO_MARCA_MINUTOS` | Duración de la marca de IP + navegador | `30` |
| `PORTERO_ENUM_IDS` / `PORTERO_ENUM_404` | Umbrales del detector de enumeración | `8` / `15` |
| `PORTERO_TIMEOUT` | Segundos máximos de espera a la tienda | `10` |

---

## 12. Estructura del repositorio

```text
.
├── tienda/              App Flask: módulos de cada función, seguridad, registro, oráculos y plantillas
├── portero/             Proxy, reglas, política, enumeración, copia con datos falsos, canarios,
│                        generador de pruebas, informe y scripts de operación
├── vigia/               Prototipo autónomo de las reglas de detección (24 comprobaciones propias)
├── tests/               Suite de pytest
├── scripts/             Publicación en producción y verificación del despliegue
├── demo/                Reproducción automatizada del caso de la cookie copiada
├── docs/                Planificación del equipo, guía de pruebas, triaje, pitch y hallazgos
├── Dockerfile           Imagen de producción con usuario sin privilegios
├── gunicorn.conf.py     Configuración del servidor de producción
├── DESPLIEGUE.md        Cómo actualizar y verificar la tienda publicada
├── RESPUESTA_FARADAY.md Respuesta hallazgo por hallazgo al pentest
└── DEMO.md              Guion de la demo y preguntas del jurado
```

---

## 13. Ética y tratamiento de datos

- **Aviso visible.** Al pie de cada página, tanto en la real como en la copia, se informa: *"Por seguridad, el tráfico de este sitio se registra y monitorea."*
- **La copia no tiene datos reales.** Clientes, pedidos y reseñas son inventados, con emails en dominios reservados (`example.com`, `.net`, `.org`). Solo se copian los productos, que son públicos.
- **Sin contraseñas en los registros.** Ni claves, ni CSRF, ni cookies, ni tarjetas, ni el header `Authorization` llegan a los archivos de registro.
- **Registros efímeros.** Los `*.jsonl` y las bases de la copia y de las marcas no se suben al repositorio y se borran al terminar la competencia.
- **Sin contraataque.** El portero solo decide adónde va cada visita y la anota. No escanea, no responde ataques y no toca equipos de terceros.

---

## 14. Limitaciones conocidas

- **La detección se basa en patrones.** Un ataque disfrazado puede no reconocerse. Por eso el portero desvía solo con señales claras y la seguridad real está en el código de la tienda.
- **El portero no se activó en producción durante la competencia.** El equipo priorizó no desviar a un cliente o a un jurado por error. El modo sombra muestra qué habría hecho sin riesgo.
- **No se corrió un fuzzer dedicado contra el portero.** Sí hay pruebas de sus fallas conocidas como proxy: headers falsos, URLs absolutas, redirecciones y envíos lentos.
- **Detrás de un túnel o proxy** hay que configurar `PORTERO_PROXIES=1`. Si no, todas las visitas llegan desde la misma IP y una sola marca desviaría a todos.
- **El atacante desviado pierde su sesión de la tienda real.** Es intencional: la copia usa otra clave.
- **En Windows,** gunicorn no corre (necesita `fcntl`) y los permisos `0600` no aplican en NTFS. Por eso 5 de las 361 pruebas solo corren en Linux o macOS.
- **Las pruebas cubren lo que se probó.** Cada ataque nuevo que aparezca en el registro se suma como prueba.

---

## 15. Documentación relacionada y equipo

| Documento | Contenido |
|---|---|
| [portero/README.md](portero/README.md) | Funcionamiento completo del portero, variables, canarios y demo |
| [DESPLIEGUE.md](DESPLIEGUE.md) | Actualización y verificación de la tienda publicada |
| [RESPUESTA_FARADAY.md](RESPUESTA_FARADAY.md) | Los 16 hallazgos del pentest y su prueba |
| [DEMO.md](DEMO.md) | Guion de la demo de 3 minutos y preguntas del jurado |
| [docs/GUIA_PRUEBAS.md](docs/GUIA_PRUEBAS.md) | Técnicas de prueba y auto-ataque por función |
| [docs/](docs/) | Planificación del equipo, triaje, pitch y guías |

Desarrollado en la **Picanthon 2026** por Matías Rodrigo Bellido, Juan David Chaparro y Camila.
