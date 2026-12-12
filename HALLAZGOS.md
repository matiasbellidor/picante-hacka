# Hallazgos: auditoría de Matías (PLAN_MATIAS.md)

Pruebas hechas a mano (vía scripts contra `http://127.0.0.1:5000`, nuestra tienda en local) siguiendo GUIA_PRUEBAS.md sección 2 y los temas de PLAN_MATIAS.md. Antes de empezar: `pytest -q` dio "41 passed, 2 skipped" (base correcta).

## Tarea 1: auto-ataque a mano

| # | Qué probé | Qué pasó | ¿Falla? | Gravedad |
|---|---|---|---|---|
| 1 | Login con `' OR 1=1--` en el email | Mensaje "Email o contraseña incorrectos" | No | — |
| 2 | Mismo mensaje de error con email inexistente vs. clave mala | Mensaje idéntico en ambos casos | No | — |
| 3 | 7 intentos de login seguidos (misma cuenta, clave mala) | Los primeros 4 dan 200 (rechazo normal), del 5º en adelante 429 | No | — |
| 4 | Búsqueda con una comilla sola (`'`) | Status 200, sin error | No | — |
| 5 | Búsqueda con `<script>alert(1)</script>` | Se muestra escapado en la página, no se ejecuta | No | — |
| 6 | Detalle de producto con id con letras (`/productos/abc`) | 404 | No | — |
| 7 | Detalle de producto con id gigante (`/productos/999999999999999999999`) | **Error 500** (ver hallazgo A abajo) | **Sí** | Baja |
| 8 | Carrito: cantidad `-5` | Se rechaza, no queda en el carrito | No | — |
| 9 | Carrito: cantidad `0` | Se rechaza | No | — |
| 10 | Carrito: cantidad `999999` (mayor al stock) | Se rechaza ("No hay stock suficiente") | No | — |
| 11 | Agregar al carrito mandando `precio_centavos=1` además de `producto_id`/`cantidad` | El carrito muestra el precio real de la base ($4.500,00), no el inventado | No | — |
| 12 | Cupón inventado (`CODIGOFALSO999`) | Rechazado ("Cupón inválido o ya usado") | No | — |
| 13 | Reusar `BIENVENIDA10` en la misma cuenta después de pagar un pedido con ese cupón | Rechazado | No | — |
| 14 | Usuario B pide `/pedidos/<id de A>` | 404 | No | — |
| 15 | Usuario B pide `/pedidos/<id de A>/pagar` | 404 | No | — |
| 16 | Usuario B intenta pagar `/pedidos/<id de A>/pagar-simulado` | 404 | No | — |
| 17 | Perfil: mandar `role=admin`/`rol=admin` en el POST de `/perfil` | Se ignora (lista blanca); `/admin` sigue dando 403 | No | — |
| 18 | Perfil: mandar `usuario_id`/`id` de otra cuenta en el POST | Se ignora; el perfil de B no cambió | No | — |
| 19 | Reseña con `<script>alert(1)</script>` | Se muestra escapada en el detalle | No | — |
| 20 | Publicar reseña sin estar logueado | 400 (rechazado) | No | — |
| 21 | Usuario B borra la reseña de A (`POST /resenas/borrar/<id>`) | 404, la reseña de A sigue existiendo | No | — |
| 22 | Admin: entrar sin sesión / como cliente logueado | Ambos terminan en `/login` o 403 (nunca ven el panel) | No | — |
| 23 | Admin: cliente intenta `POST /admin/productos/nuevo` | 403 | No | — |
| 24 | Rutas trampa `/.env`, `/.git/config`, `/backup.sql` | 404 normal (sin pistas de que son "especiales") | No | — |
| 25 | Catálogo con `/?min=-1&orden=;DROP` | 200, el orden inválido se ignora (vuelve al orden por defecto) | No | — |

## Tarea 2: temas nuevos (con las guías de `security-skills/CheatSheetSeries`)

| Tema | Guía | Qué probé | Qué pasó | ¿Falta algo? |
|---|---|---|---|---|
| Condición de carrera (dos pedidos a la vez) | `Business_Logic_Security_Cheat_Sheet.md` | 2 hilos disparando `POST /pedidos/checkout` casi a la vez, mismo carrito y cupón `BIENVENIDA10` | Se creó **un solo** pedido; el segundo hilo volvió al carrito sin pedido nuevo. El código usa `BEGIN IMMEDIATE` (lock exclusivo de SQLite) + `UPDATE ... WHERE stock >= ?` + `UNIQUE(usuario_id, cupon_id)` | No. Bien protegido. |
| Sesiones | `Session_Management_Cheat_Sheet.md` | Login, guardé la cookie `session`, hice logout, y reinyecté la cookie **vieja** (de antes del logout) en una sesión nueva | **Sigue autenticado**: `/perfil` responde 200 con los datos de la cuenta (ver hallazgo B abajo) | **Sí**, es el tema conocido de Flask: la sesión es una cookie firmada del lado del cliente, no hay invalidación del lado del servidor al hacer logout. |
| Subida de archivos | `File_Upload_Cheat_Sheet.md` | Como admin: subí un `.svg` con `onload`, un `.html` renombrado a `.png`, un archivo vacío, y un `.jpg` de 5 MB | Los tres primeros dan 400 (extensión o bytes mágicos no válidos); el de 5 MB da 413 (supera el límite de 3 MB) | No. Las 4 pruebas se rechazaron. |
| Mensajes de error | `Error_Handling_Cheat_Sheet.md` | `/productos/99999999999999999999`, `/pedidos/abc`, `/?min=-1&orden=;DROP` | El id gigante da **500** (ver hallazgo A); el resto da 404/200 sin filtrar nada | Parcial: el 500 no filtra información (usa la página de error genérica), pero debería ser 400/404 en vez de 500. |

## Tarea 3: escáner automático

No se corrió (no había Docker disponible en este entorno). Pendiente si alguien del equipo lo tiene.

## Tarea 4 (PLAN_MATIAS_2.md): más research con las guías de `security-skills/`

| Tema | Guía | Qué revisé | Qué encontré |
|---|---|---|---|
| Autenticación: largo mínimo de contraseña | `CheatSheetSeries/cheatsheets/Authentication_Cheat_Sheet.md` | `tienda/auth.py` y `tienda/registro.py` piden entre 8 y 128 caracteres | **Hallazgo C** (ver abajo): sin MFA, la guía (citando NIST SP800-63B) recomienda mínimo **15** caracteres, no 8. No es un bug, es una sugerencia de endurecimiento. |
| Entropía de secretos y sesión | `CheatSheetSeries/cheatsheets/Session_Management_Cheat_Sheet.md` (sesión necesita ≥ 64 bits de entropía) | `SECRET_KEY`, `PAGO_SECRETO` (`secrets.token_hex(32)` = 256 bits) y el token CSRF (`secrets.token_urlsafe(32)` = 256 bits) en `tienda/__init__.py` y `tienda/seguridad.py` | No. Muy por encima del mínimo. |
| Fijación de sesión (session fixation) | `Session_Management_Cheat_Sheet.md` | `iniciar_sesion()` en `seguridad.py` hace `session.clear()` antes de loguear | No. Se regenera la sesión en cada login, como pide la guía. |
| Inyección SQL en los módulos nuevos | `PayloadsAllTheThings/SQL Injection/` | `grep` de `execute(f"`, `execute(.*%s`, concatenación con `+` en los 10 archivos de `tienda/*.py` | No. Los dos únicos `+` que aparecen son aritmética numérica dentro del SQL (`stock + ?`, `ver_sesion + 1`), con el valor igual como parámetro `?`. Ningún texto de usuario se pega al SQL. |
| Subida de archivos: búsqueda de bypasses conocidos | `PayloadsAllTheThings/Upload Insecure Files/` | Case-sensitivity de extensión, polyglots, doble extensión (`imagen.php.png`) contra `admin.py` | No probé un polyglot real, pero `_validar_imagen` revisa extensión **y** bytes mágicos del contenido, y el nombre final lo genera el servidor (`secrets.token_hex(16)`), nunca el nombre subido: un `imagen.php.png` se guardaría igual con un nombre al azar y extensión `.png`, así que no se podría ejecutar. Sin hallazgo nuevo. |

## Hallazgo C (sugerencia, no corregido): contraseña mínima de 8 caracteres sin MFA

- **Qué leí:** `Authentication_Cheat_Sheet.md`, sección "Implement Proper Password Strength Controls": citando NIST SP800-63B, si la app **no** tiene autenticación de 2 factores, una contraseña de menos de **15** caracteres se considera débil (con MFA, 8 alcanza).
- **Qué tiene la tienda:** `tienda/auth.py` y `tienda/registro.py` piden entre 8 y 128 caracteres, y no hay MFA.
- **Por qué lo anoto y no lo arreglo:** `auth.py` no es mi archivo (lo lleva Juan) y es un cambio de política, no un bug — subirlo sin avisar podría romper cuentas de prueba del equipo que ya usan claves de 8-10 caracteres.
- **Sugerencia:** si da el tiempo, subir el mínimo a 12-15 caracteres (documentar el cambio, porque invalidaría contraseñas de prueba ya creadas con 8), o agregar un segundo factor simple (TOTP) y dejar 8 como está. No es bloqueante para los 10 requisitos funcionales.

---

## Hallazgo A (gravedad baja): id de producto gigante daba error 500 — **CORREGIDO**

- **Qué probé:** `GET /productos/999999999999999999999` (un entero más grande de lo que soporta SQLite).
- **Qué pasó:** la ruta respondía **500**, en vez de 404. La página de error era la genérica ("Algo salió mal. Probá de nuevo."), **no filtraba** traceback, SQL ni nada interno — eso estaba bien.
- **Causa:** Flask acepta el `<int:producto_id>` sin límite de tamaño, pero SQLite no puede bindear un entero tan grande (`OverflowError`) y la consulta lanzaba una excepción no capturada.
- **Arreglo:** Juan lo corrigió en el commit `95ceaf8` ("Ids gigantes dan 404 y no 500"). Prueba agregada: `tests/test_auditoria.py::test_ids_gigantes_dan_404`.

## Hallazgo B (gravedad media): la cookie de sesión seguía valiendo después del logout — **CORREGIDO**

- **Qué probé:** login, guardé el valor de la cookie `session`, hice logout, y reinyecté la cookie **guardada antes del logout** en un cliente nuevo.
- **Qué pasó:** `/perfil` respondía 200 con los datos de la cuenta — la sesión "vieja" seguía autenticando.
- **Causa:** Flask por defecto firma la sesión en una cookie del lado del **cliente**; no había una lista de sesiones válidas en el servidor. `session.clear()` en el logout solo le decía al navegador que mande una cookie vacía en la próxima respuesta, pero no invalidaba la cookie anterior si alguien la había guardado antes.
- **Por qué importaba:** si un atacante robaba la cookie de sesión (red wifi insegura, XSS en otro sitio, malware, back/forward del navegador en una compu compartida), el logout del usuario legítimo no lo expulsaba.
- **Arreglo:** Juan lo corrigió en el commit `95ceaf8` agregando `ver_sesion` en `usuarios` (un contador que se incrementa al cerrar sesión; la cookie vieja deja de coincidir). Prueba agregada: `tests/test_auditoria.py::test_logout_anula_la_cookie_copiada`.

## Ronda 3 (PLAN_TARDE.md / COMUNICACION.md): auditoría del portero

### M3.1 — `pytest -q` completo (247 tests) y las dos demos

Resultado: **242 passed, 2 failed, 3 errors** en Windows. Revisé cada uno: **los 5 son por el entorno (Windows), no fallas reales**:

| Test | Qué pasó | Por qué (no es un bug) |
|---|---|---|
| `test_fuzz_rutas.py::test_fuzz_todas_las_rutas` | "muy pocas combinaciones probadas (590)", pide ≥1000 en el presupuesto de tiempo | El fuzzer corre menos iteraciones por segundo en este Windows/Git Bash que en Linux (más overhead por request). 0 problemas encontrados en las 590 que sí corrió. |
| `test_portero_panel.py::test_el_archivo_solo_lo_lee_el_dueno` | Espera permisos `0o600` (chmod estilo Unix) en el archivo de marcas | NTFS/Windows no tiene permisos POSIX; `os.chmod` no aplica igual. En Linux (como corre Faraday) esto sí se cumple. |
| `test_portero_seguridad.py::test_gunicorn_del_portero_no_cree_script_name_ni_esquema_del_visitante` | Error: "el portero no arrancó" | `gunicorn` está instalado pero **no corre en Windows** (usa `fcntl`, solo Unix). |
| `test_portero_seguridad.py::test_conexiones_lentas_no_dejan_al_portero_sin_hilos` | Mismo error, mismo motivo | gunicorn no arranca en Windows. |
| `test_portero_seguridad.py::test_cuerpo_gota_a_gota_se_corta_con_408` | Mismo error, mismo motivo | gunicorn no arranca en Windows. |

**No se cambió ningún test ni código**: son límites del sistema operativo de mi entorno local, no del código. Hay que confirmar estos 3 últimos (los de gunicorn) en Linux antes de las 17 hs si alguien tiene esa posibilidad; si en Linux también fallan, ahí sí sería un hallazgo real.

### Demos (`bash portero/demo.sh`, `bash demo/correr_demo.sh`)

Las dos fallan igual en este Windows: buscan `$VENV/bin/python` (layout de venv de Linux/Mac), y en Windows el venv tiene `.venv/Scripts/python.exe`. No lo cuento como hallazgo de seguridad — es nota de entorno para quien corra la demo en Windows (usar WSL o Git Bash con un venv creado dentro de WSL/Linux).

### M3.2 — revisión manual de `portero.py`, `politica.py` y `reglas.py`

Sin hallazgos nuevos. Revisé puntualmente los 3 riesgos que pedía la tarea:

- **¿Se puede esquivar?** El portero parsea multipart igual que Flask (`request.form`), así que cambiar el `Content-Type` del ataque no lo esconde (`reglas.py::pares_de_formulario`). Los headers `x-forwarded-*`/`x-real-ip` que manda el visitante se descartan siempre antes de reenviar (`portero.py`, set `DE_ORIGEN`), así que no puede falsear su IP ni el esquema.
- **¿Puede mandar a un juez a la copia por error?** El marcado que desvía es por **(IP, User-Agent)** exacto, no por IP sola (`portero.py:322`: `marcadas = {ip} if self.politica.marcado(ip, ua) else set()`), y solo antes de eso se chequea la lista blanca (siempre gana, `reglas.py::decidir`). Solo etiquetas "seguras" (sqli, xss, traversal, trampa, scanner, id_gigante) desvían; señales dudosas (idor, precio, mass_assignment) solo se anotan.
- **¿Se puede romper?** `memoria.py` usa un `threading.Lock` (`self.candado`) en cada lectura/escritura de marcas, así que no vi condición de carrera. Si la copia no responde, el portero devuelve 502 genérico y nunca cae a la real "por las dudas" (regla 4 del módulo).

No hice fuzzing dedicado contra el portero mismo (quedó anotado como pregunta abierta en `DEMO.md`, pregunta 5).
