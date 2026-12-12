# El portero

Un portero adelante de la tienda. Los clientes normales pasan a la tienda **real**.
Los atacantes (solo cuando estamos seguros) van a una tienda **copia** con datos falsos,
donde grabamos todo lo que hacen y lo convertimos en pruebas.

```
Visitante → PORTERO :9000 ─┬─ normal   → tienda REAL  :9001 (base real)
                           └─ atacante → tienda COPIA :9002 (base con datos falsos)
                                              ↓
                                  graba el ataque (copia.jsonl)
                                              ↓
                       genera pruebas → se corren contra la REAL
```

## Reglas

0. **Modo sombra por defecto (freno de mano).** Con `PORTERO_MODO` sin definir (o `sombra`)
   el portero decide todo igual y anota lo que **hubiera** hecho (`"destino_sombra": "copia"`),
   pero manda **siempre** a la real. Para desviar de verdad: `PORTERO_MODO=activo`
   (`demo.sh` lo pone). El panel muestra el modo y "hubiera desviado N".
1. **Solo desvía cuando está seguro.** Desvían: rutas trampa (`/.env`, `/.git/config`...),
   archivos sensibles (`/phpmyadmin`, `/backup`...), inyección SQL, `<script>` y parecidos,
   `../`, herramientas de ataque en el User-Agent (sqlmap, nikto, nuclei...) y un id de 10
   dígitos o más en la ruta (`/pedidos/12345678901`).
2. **Lo dudoso solo se anota** (va a la real): mirar `/pedidos/5`, cantidades negativas,
   campos `rol=admin`, URLs internas, comandos. Ante la duda, a la real.
3. **Se marca IP + navegador, nunca la IP sola**, y la marca vence a los
   `PORTERO_MARCA_MINUTOS` (30; se renueva si sigue atacando). En el wifi de la sede muchos
   comparten la IP pública: marcar a un atacante no manda a la copia al juez de al lado.
   Con `PORTERO_MEMORIA` (por defecto en `levantar.sh`) se guarda en `marcadas.db` y
   sobrevive a un reinicio. Se recuerdan hasta 50.000 marcas; al pasarse, se olvidan las más viejas.
   Las marcas viejas solo por IP de un archivo anterior se ignoran.
4. **Si la copia se cae**, el atacante recibe un error genérico. **Nunca** se lo manda a la real.
5. **Lista blanca:** las IPs de `PORTERO_LISTA_BLANCA` nunca se desvían.
6. **Puntaje (siempre en sombra):** señales dudosas suman puntos por IP + navegador: IDOR,
   muchos ids distintos o ids ajenos (403/404) en poco tiempo, webhook de pago sin firma o
   con firma inválida, `X-Forwarded-For` puesto por el cliente, herramientas que no son
   navegador (curl, python-requests...) pidiendo `/admin`, `pagar-simulado` o el webhook.
   Solo se anota `"sospecha": "sospechoso (N puntos)"`; **nunca desvía**. Ver `politica.py`.
7. **Enumeración (la única señal de puntaje que marca).** Por IP + navegador, en una ventana
   deslizante de 60 s: si pide **8 ids distintos** de `/pedidos/<n>` o rutas `/admin/...`, o junta
   **15 respuestas 404**, suma puntos fuertes (`enumeracion_ids` / `muchos_404`, 8 puntos) y:
   en `activo` se **marca** como atacante (`"marcado": "enumeracion"`; lo siguiente va a la copia);
   en `sombra` **solo se anota** (`"marcaria": "enumeracion"`). La lista blanca nunca se marca.
   Un cliente que mira sus pedidos y el catálogo no llega (`/productos/<n>` no cuenta, ni los 404
   que pide el navegador solo: `/favicon.ico`, `/apple-touch-icon*.png`, `/.well-known/...`).
   El admin de la tienda, que sí recorre `/admin/...`, conviene que esté en la lista blanca.
   Memoria acotada: solo recuerda a quien pidió un id o recibió un 404, como mucho 10.000
   visitantes (se olvidan los más viejos), y los que no aparecen en 60 s se borran solos.
   Ver `enumeracion.py`.

Para no desviar a un cliente por error:
- Las contraseñas y el CSRF **no se analizan** (una clave como `Hola'#2026` no desvía).
- En reseñas, nombre y dirección, la inyección SQL solo cuenta si es clara
  (`union select`, `or 1=1`, `sleep(5)`...). "Muy bueno 'de verdad' -- 10 puntos" no desvía.
- No se miran las cookies ni el Referer.

## Archivos

| Archivo | Qué es |
|---|---|
| `portero.py` | El portero: recibe, decide, reenvía y anota |
| `reglas.py` | La decisión (usa las reglas de `tienda/reglas_vigia.py` sin cambiarlas) |
| `datos_falsos.py` | Siembra la copia con clientes, pedidos de hoy y reseñas inventados pero creíbles (emails en `example.com/.net/.org`), y copia los productos de la real |
| `canarios.py` | Canarios y cebos: lista, `buscar <archivo>`, `es_canario(texto)` y los envoltorios de copia (`/.env` falso, anota `canario_leido`) y real (anota `canario_robado`) |
| `politica.py` | Modo sombra/activo, marcas por IP + navegador y puntaje de sospecha |
| `enumeracion.py` | Detector de enumeración: muchos ids distintos o muchos 404 en 60 s (marca en modo activo) |
| `generar_pruebas.py` | Convierte los ataques grabados en `tests/test_desde_ataques.py` |
| `informe.py` | Arma `INFORME_ATAQUES.md`: una fila por ataque (OWASP, prueba, resultado, qué lo frena) |
| `levantar.sh` | Levanta real, copia y portero en `127.0.0.1` |
| `publicar.sh`, `volver_atras.sh`, `marcas.sh` | Ponerlo adelante de la tienda online sin cambiar el link, volver atrás y manejar IPs marcadas. Ver `PUBLICAR.md` |
| `memoria.py` | Guarda las IPs marcadas (con motivo y hora) para que sobrevivan a un reinicio |
| `estado.py` | Panel en la terminal: `python -m portero.estado [--seguir]` |
| `gunicorn_portero.py` | Configuración de gunicorn del portero: no le cree a headers `X-Forwarded-*` y corta conexiones lentas |
| `decisiones.jsonl` | Una línea por visita: IP, ruta, etiquetas, destino (sin contraseñas). Se crea al usarlo |
| `copia.jsonl` | Registro de la tienda copia (lo que hizo el atacante). Se crea al usarlo |
| `copia.db` | Base de la copia (datos falsos). Se crea al usarlo |
| `marcadas.db` | IPs marcadas (SQLite, permisos 0600). Se crea al usarlo |

| `canarios.jsonl` | Canarios leídos en la copia, cebos servidos y canarios robados que llegaron a la real. Se crea al usarlo |

Los `.jsonl` y `.db` no se suben al repo.

## Cómo correrlo

```bash
# Desde la raíz del repo. Necesita flask y gunicorn (requirements.txt).
PORTERO_LISTA_BLANCA="1.2.3.4,10.0.0.0/8" bash portero/levantar.sh
```

Todo queda en `127.0.0.1` (nada expuesto a la red). Ctrl+C apaga los tres.

Variables útiles:

| Variable | Para qué |
|---|---|
| `PYTHON` | Python a usar (por defecto `python3`) |
| `PORTERO_LISTA_BLANCA` | IPs o redes que nunca se desvían, separadas por coma |
| `PORTERO_PROXIES` | Cuántos proxies hay **adelante** del portero (por defecto 0). Ver "Cuidado" |
| `DATABASE_REAL` | Base de la tienda real (por defecto `instance/tienda.db`) |
| `PORTERO_TIMEOUT` | Segundos máximos de espera a la tienda (por defecto 10) |
| `PORTERO_MEMORIA` | Archivo de IPs marcadas (`levantar.sh`: `portero/marcadas.db`; vacío = solo en RAM) |
| `PORTERO_MEMORIA_MAX` | Cuántas IPs recordar como máximo (por defecto 50.000) |
| `PORTERO_LECTURA` | Segundos máximos de espera a que el visitante mande más datos (por defecto 10) |
| `PORTERO_MODO` | `sombra` (por defecto: anota, no desvía) o `activo` (desvía a la copia). `levantar.sh` y `demo.sh` usan `activo` |
| `PORTERO_MARCA_MINUTOS` | Minutos que dura la marca de IP + navegador (por defecto 30) |
| `PORTERO_ENUM_IDS` | Ids distintos de `/pedidos/<n>` o `/admin/...` en la ventana para marcar (por defecto 8) |
| `PORTERO_ENUM_404` | Respuestas 404 en la ventana para marcar (por defecto 15) |
| `PORTERO_ENUM_SEGUNDOS` | Largo de la ventana deslizante del detector de enumeración (por defecto 60) |
| `PORTERO_ENUM_MAX_VISITANTES` | Visitantes que recuerda el detector como máximo (por defecto 10.000) |

Un valor raro o menor o igual a 0 en las `PORTERO_ENUM_*` vuelve al de por defecto (y se avisa).

## Demo (salida real)

En Linux, `curl --interface 127.0.0.2` sale desde otra IP local: así el cliente
(`127.0.0.1`) y el atacante (`127.0.0.2`) son dos visitantes distintos.

```bash
B=http://127.0.0.1:9000
# Cliente normal
curl -s -o /dev/null -w "%{http_code}\n" "$B/?q=mate"                                   # 200
# Atacante
curl -s -o /dev/null -w "%{http_code}\n" --interface 127.0.0.2 "$B/.env"                # 404 (de la copia)
curl -s -o /dev/null -w "%{http_code}\n" --interface 127.0.0.2 "$B/?q=%27%20OR%201%3D1--"   # 200 (de la copia)
curl -s -o /dev/null -w "%{http_code}\n" --interface 127.0.0.2 "$B/productos/1"         # 200 (sigue en la copia)
```

Lo que anotó el portero (`decisiones.jsonl`, resumido):

```
127.0.0.1 GET /registro                      -> real  normal
127.0.0.1 POST /registro                     -> real  normal
127.0.0.1 GET / q=mate                       -> real  normal
127.0.0.2 GET /.env                          -> copia ataque      [ruta_sensible, trampa]
127.0.0.2 GET / q=' OR 1=1--                 -> copia ip_marcada  [sqli]
127.0.0.3 GET / q=<script>alert(1)</script>  -> copia ataque      [xss]
127.0.0.4 GET / id=1  (User-Agent sqlmap)    -> copia ataque      [scanner]
127.0.0.4 GET /static/../../etc/passwd       -> copia ip_marcada  [traversal]
127.0.0.2 GET /productos/1                   -> copia ip_marcada
127.0.0.5 GET /.env   (lista blanca)         -> real  lista_blanca [ruta_sensible, trampa]
```

Para mirarlo en vivo (ideal para proyectar), en otra terminal:

```bash
python -m portero.estado            # una foto
python -m portero.estado --seguir   # se refresca cada 2 s; Ctrl+C para salir
```

Muestra visitas totales, cuántas fueron a la real y a la copia, las IPs marcadas con
motivo y hora, los ataques más vistos y las últimas 10 decisiones. Lo que manda el
visitante se muestra escapado (un atacante no puede meter códigos en la terminal).

Después, convertir los ataques en pruebas y correrlas contra la tienda real:

```bash
python -m portero.generar_pruebas        # "13 ataques únicos -> tests/test_desde_ataques.py"
python -m pytest -q tests
```

Informe para mostrar (una fila por ataque único: hora, IP a medias, qué intentó, OWASP Top 10,
real o copia, prueba generada, si pasa contra la real y qué lo frena en el código):

```bash
python -m portero.informe                                  # con portero
python -m portero.informe --registro instance/registro.jsonl   # sin portero (registro de la tienda)
```

Escribe `INFORME_ATAQUES.md` y `INFORME_ATAQUES_pruebas.py` (tienen datos reales: no se suben).

Cada prueba generada repite un ataque (método + ruta + parámetros, sin secretos) contra una
tienda real nueva y verifica: que no hay error 500, que no se filtra nada (errores internos,
hashes, datos de otro usuario) y que el texto del ataque no vuelve sin escapar.

## Pruebas del portero

`tests/test_portero.py`:
- un cliente normal completo (registro, login, catálogo, buscar "mate", carrito, cupón,
  checkout, perfil, reseña) con clave, nombre y dirección "raros" **nunca** se desvía;
- `/.env`, `?q=' OR 1=1--`, `<script>`, `../` y User-Agent sqlmap **sí** se desvían;
- la IP marcada sigue yendo a la copia; otro visitante sigue en la real;
- la lista blanca nunca se desvía; un `X-Forwarded-For` falso no sirve para esquivar;
- copia caída → error genérico 502, y la real no recibe nada;
- el reenvío conserva método, ruta, query, cuerpo, headers y varias cookies.

`tests/test_portero_enumeracion.py`: recorrer 8 pedidos o rutas `/admin`, o 15 404, marca en
activo y solo se anota en sombra; la ventana es deslizante; la lista blanca no se marca; un cliente
que compra 3 veces, mira sus pedidos y el catálogo nunca llega; muchas claves distintas no hacen
crecer la memoria; el pie de la tienda trae el aviso legal.

`tests/test_portero_seguridad.py` (fallas del propio portero): headers de esquema/IP falsos,
`SCRIPT_NAME` que escondía la ruta trampa, URL absoluta y métodos raros (no es proxy abierto),
redirects que filtraban el puerto interno o un Host falso, cuerpo cortado o lento y slowloris.

## Canarios y cebos

Cada cliente inventado de la copia lleva un código único (ej. `csvfpg`): en el email
(`lucia.ferreyra+csvfpg@example.com`) y en las 3 letras del código postal de su dirección
(`C1406MTD`). La copia además sirve un `/.env` falso con claves, token y un cupón inventados,
y real y copia sirven el mismo `robots.txt`, que "esconde" rutas trampa (`/admin-viejo/`, `/backup/`).

```bash
python -m portero.canarios listar                          # todos los canarios
python -m portero.canarios buscar instance/registro.jsonl  # 0 = limpio, 3 = ALERTA
```

- **Canario leído:** la copia anota en `canarios.jsonl` qué canarios mostró, a qué IP y en qué página.
- **Canario robado:** si a la **real** llega un dato que solo existe en la copia (login con un
  email canario o con la clave del `.env` falso, el cupón falso en el carrito), se anota con
  etiqueta `canario_robado`. `es_canario(texto)` es una función pura para que el portero marque la IP.
- Los canarios no son de nadie: personas inventadas, dominios reservados, claves al azar.

## Ética y datos

- Al pie de cada página de la tienda (real y copia) se avisa: *"Por seguridad, el tráfico de este
  sitio se registra y monitorea."*
- La copia **no tiene datos reales**: clientes, pedidos y reseñas inventados (emails en dominios
  reservados `example.com/.net/.org`). Solo se copian los productos, que son públicos.
- **No se guardan contraseñas**: ni las claves ni el CSRF ni las cookies llegan a los registros
  (`decisiones.jsonl`, `copia.jsonl`); el formulario se anota solo si fue a la copia, y sin secretos.
- Los registros (`*.jsonl`, `copia.db`, `marcadas.db`) **se borran al terminar** el hackathon y no
  se suben al repo.
- **Nunca se contraataca**: el portero solo decide adónde va cada visita y anota. No escanea, no
  responde ataques ni toca equipos de nadie.

## Cuidado

- **Detrás de un túnel o proxy** todas las visitas llegan desde `127.0.0.1`. Sin
  `PORTERO_PROXIES=1`, el primer atacante marcaría esa IP y **todos** irían a la copia.
  Con `PORTERO_PROXIES=1` el portero usa la IP que pone el túnel en `X-Forwarded-For`
  (solo si de verdad hay un túnel adelante; si no, cualquiera la falsea).
- El atacante desviado pierde su sesión de la real (la copia tiene otra clave). Es a propósito.
- No se pone adelante de la tienda online sin que el equipo lo decida. Cómo hacerlo: `PUBLICAR.md`.
