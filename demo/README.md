# Demo: "cerrar sesión no cerraba la sesión"

Parte técnica de la demo en vivo (el guion está en `DEMO.md`).

## Cómo correrla (1 comando)

Desde la raíz del repo:

```bash
bash demo/correr_demo.sh
```

Si el venv con Flask y gunicorn está en otro lado:

```bash
VENV=/ruta/al/.venv bash demo/correr_demo.sh
```

Para correrla sin interacción (sin pausas, por ejemplo en CI o para probarla rápido):

```bash
DEMO_SIN_PAUSA=1 bash demo/correr_demo.sh
```

Variables de entorno:

- `VENV`: venv con flask y gunicorn (por defecto `.venv` del repo).
- `DEMO_TMP`: carpeta para los archivos temporales (por defecto una nueva con `mktemp`).
- `DEMO_PUERTO_VIEJO` / `DEMO_PUERTO_NUEVO`: puertos de la tienda vieja y la actual (por defecto `18901` y `18902`).
- `DEMO_SIN_PAUSA=1`: no pausa entre pasos (sin ella, el script espera Enter entre cada bloque para la demo en vivo).

Si algo falla en el momento (red, venv, lo que sea), `demo/salida_ejemplo.txt` tiene un ejemplo completo de la salida esperada como plan B para mostrar en la demo en vivo.

Qué hace el script:

1. Saca de git la versión **vieja** (commit `9c4fb63`, antes del arreglo) a una carpeta temporal.
2. Levanta dos tiendas con gunicorn, **solo en 127.0.0.1** (nadie de la red las ve):
   - vieja en `127.0.0.1:18901`
   - actual en `127.0.0.1:18902`

   Cada una con su base de datos y su registro temporales, y `PAGO_SIMULADO=1`.
3. Corre `demo/ataque_cookie.py` contra las dos.
4. Apaga las dos tiendas y borra los temporales (también si cortás con Ctrl+C).

El ataque solo se puede correr suelto contra una tienda propia:

```bash
python3 demo/ataque_cookie.py http://127.0.0.1:18902
```

Usa solo la librería estándar de Python (no hace falta `requests`).

## Qué se ve en pantalla

Salida real:

```
############  1) TIENDA VIEJA (antes del arreglo)  ############

Atacando http://127.0.0.1:18901
  -> Usuario registrado: victima-3f380669@demo.test
  -> Login correcto
  -> Cookie copiada: session=eyJfcGVybWFuZW50Ijp0cnVlL...
  -> Con la copia se ve el perfil (normal: todavía no cerró sesión)
  -> La víctima hizo LOGOUT
  -> GET /perfil/ con la cookie vieja -> HTTP 200

============================================================
  VULNERABLE: entré con la cookie vieja
  (se ve el perfil de victima-3f380669@demo.test)
============================================================

############  2) TIENDA ACTUAL (con el arreglo)  ############

Atacando http://127.0.0.1:18902
  ...
  -> La víctima hizo LOGOUT
  -> GET /perfil/ con la cookie vieja -> HTTP 302 /login?siguiente=/perfil/

============================================================
  PROTEGIDO: la cookie vieja ya no sirve
  (me manda al login)
============================================================
```

## Texto para los 3 minutos (4 bloques)

### 1. El problema (30 s)

"En la tienda, cuando cerrabas sesión, en realidad no se cerraba. Flask guarda la
sesión en una cookie **firmada**: el servidor no guarda nada, solo revisa la firma.
Al hacer logout el navegador borra su cookie, pero si alguien ya tenía una copia
(una compu compartida, un proxy, un malware), esa copia seguía teniendo una firma
válida. O sea: el logout no echaba al que te robó la cookie."

### 2. El ataque (45 s)

"Lo mostramos en vivo con dos copias de la tienda: la de antes y la de ahora.
El script registra un usuario, hace login, **copia la cookie**, hace logout y después
entra a /perfil/ con la cookie vieja.
En la tienda vieja: *VULNERABLE, entré con la cookie vieja* — vemos el perfil de la víctima.
En la actual: *PROTEGIDO* — nos manda al login."

### 3. El arreglo (60 s)

"Cada usuario tiene un número de versión de sesión en la base. Al hacer login se
copia ese número dentro de la cookie. Al hacer logout el número **sube**. En cada
pedido comparamos: si el número de la cookie no es el de la base, la cookie no sirve."

Las líneas clave (commit `95ceaf8`):

```diff
# tienda/db.py: nueva columna
+    ver_sesion INTEGER NOT NULL DEFAULT 0,

# tienda/seguridad.py: al entrar, la cookie guarda la versión actual
     session["usuario_id"] = usuario_id
+    session["ver_sesion"] = fila["ver_sesion"] if fila else None

# tienda/seguridad.py: al salir, la versión sube (todas las copias quedan viejas)
+def cerrar_sesion():
+    db.execute("UPDATE usuarios SET ver_sesion = ver_sesion + 1 WHERE id = ?", (uid,))
+    session.clear()

# tienda/seguridad.py: en cada pedido se compara
-            if g.usuario is None:
+            if g.usuario is None or g.usuario["ver_sesion"] != session.get("ver_sesion"):
+                g.usuario = None
                 session.clear()

# tienda/auth.py: el logout usa la función nueva
-    session.clear()
+    cerrar_sesion()
```

"Es un cambio chico: una columna, una suma en el logout y una comparación."

### 4. La prueba (45 s)

"No alcanza con mostrarlo una vez: dejamos una prueba automática para que no vuelva.
`tests/test_auditoria.py::test_logout_anula_la_cookie_copiada` copia la cookie a otro
cliente, comprueba que antes del logout anda, hace logout y exige que la copia **ya no
entre**. Y como control, que volver a hacer login sí funcione."

```bash
python -m pytest tests/test_auditoria.py -k logout_anula -v
```

La prueba usa el cliente de pruebas de Flask; la demo de arriba muestra lo mismo
contra un servidor real con gunicorn.
