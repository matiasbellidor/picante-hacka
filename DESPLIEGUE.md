# Cómo actualizar y verificar la tienda publicada

El informe de Faraday encontró que la causa de casi todo fue el *deployment drift*:
los arreglos estaban en `main`, pero la tienda online seguía con una versión vieja.
Regla: **después de cada actualización, se verifica. Si no pasó la verificación, no está publicada.**

## Actualizar

```bash
scripts/actualizar_produccion.sh                     # publica origin/main en ~/tienda-online
scripts/actualizar_produccion.sh mi-rama             # otra rama o un commit
PAGO_SIMULADO=1 scripts/actualizar_produccion.sh     # con la pasarela de prueba (por defecto 0)
```

El script:

1. Copia exactamente ese commit con `git archive` (sin `.git`, sin la base, sin `secretos.env`).
2. Guarda antes una copia de `tienda.db` (`tienda.db.antes-FECHA`).
3. Reinicia gunicorn en `127.0.0.1:8000` con `PROXIES=1`, `COOKIE_SEGURA=1` y los secretos de `secretos.env`.
4. Anota el commit publicado en `VERSION_PUBLICADA`.
5. Corre el verificador. Si falla, muestra un cartel de ATENCIÓN y sale con código 1.

## Verificar (en cualquier momento, también contra el link público)

```bash
python3 scripts/verificar_despliegue.py http://127.0.0.1:8000
python3 scripts/verificar_despliegue.py https://link-publico-de-la-tienda
```

Solo hace pedidos GET (no crea cuentas ni pedidos). Revisa:

| Chequeo | Versión vieja | Versión arreglada |
|---|---|---|
| `/productos/99999999999999999999` | 500 | 404 |
| Headers CSP, X-Frame-Options, X-Content-Type-Options, Permissions-Policy (y HSTS con https) | faltan | presentes |
| Cookie de sesión | sin HttpOnly/SameSite | con HttpOnly y SameSite (y Secure con https) |
| `GET /pedidos/1/pagar-simulado` sin login | 200 | nunca 200 |
| `/.env` y `/.git/config` | podían devolver el archivo | 404 |

Muestra ✅/❌ por chequeo y sale con código 1 si algo falla. Las rutas trampa
(`/.env`, `/.git/config`) quedan anotadas en el registro de ataques: es esperable.

## Sesiones y contraseñas

- La sesión de un **admin** vence a los **30 minutos** sin actividad (la de un cliente, a las 8 horas).
- En **Perfil** hay un botón **"Cerrar todas mis sesiones"**: anula todas las cookies de la cuenta, también las copiadas.
- Cambiar la contraseña (en Perfil) cierra las demás sesiones.
- Contraseñas: mínimo **10 caracteres**, al registrarse y al cambiarla.
