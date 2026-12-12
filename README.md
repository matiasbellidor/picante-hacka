# picante-hacka

Tienda online segura para Picanthon 2026.

## Correr la tienda

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PAGO_SIMULADO=1 flask --app tienda run --debug
```

`PAGO_SIMULADO=1` prende la pasarela de prueba (sandbox): cualquier cliente puede
"pagar" sin plata. Sin esa variable está apagada.

Abrir http://127.0.0.1:5000. La base se crea sola con 10 productos y el cupón `BIENVENIDA10`.

**Crear un admin** (la contraseña se pide por teclado):

```bash
flask --app tienda crear-admin admin@tienda.com
```

**En producción:**

```bash
SECRET_KEY=algo-largo-y-al-azar PAGO_SECRETO=otro-secreto COOKIE_SEGURA=1 PROXIES=1 gunicorn "tienda:create_app()"
```

Nunca usar `--debug` en producción.

**Actualizar y verificar la tienda publicada:** ver [DESPLIEGUE.md](DESPLIEGUE.md).

```bash
scripts/actualizar_produccion.sh                              # publica origin/main y verifica
python3 scripts/verificar_despliegue.py http://127.0.0.1:8000 # solo verifica (pedidos GET)
```

| Variable | Para qué |
|---|---|
| `SECRET_KEY` | Firma las cookies de sesión. Obligatoria y secreta. |
| `PAGO_SECRETO` | Firma los avisos de la pasarela de pago. Obligatoria y secreta. |
| `COOKIE_SEGURA=1` | Cookie solo por HTTPS y header HSTS. Siempre en producción (el Dockerfile ya la trae). |
| `PROXIES=1` | Cuántos proxies hay delante de la tienda (la plataforma suele poner 1). Con eso se lee la IP real del cliente para los límites de intentos. Sin proxy: no poner nada (0). |
| `PAGO_SIMULADO=1` | Pasarela de prueba. Solo hasta tener la real: con ella cualquiera paga gratis. |

## Documentos del equipo

- [PLAN_V1.md](PLAN_V1.md): quién hace qué y las reglas de seguridad.
- [GUIA_PRUEBAS.md](GUIA_PRUEBAS.md): listas de auto-ataque y de usuario normal, y guion de la demo.
- [IDEAS_SEGURIDAD.md](IDEAS_SEGURIDAD.md): toda la investigación.
- [PITCH.md](PITCH.md): la idea para vender.
- [SECURITY.md](SECURITY.md): recursos de seguridad (submódulos) para pentestear la tienda.
- [GUIDELINES.md](GUIDELINES.md): guías de UX, legal y conversión para el ecommerce.
