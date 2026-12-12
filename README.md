# picante-hacka

Tienda online segura para Picanthon 2026.

## Correr la tienda

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app tienda run --debug
```

Abrir http://127.0.0.1:5000. La base se crea sola con 10 productos y el cupón `BIENVENIDA10`.

**Crear un admin** (la contraseña se pide por teclado):

```bash
flask --app tienda crear-admin admin@tienda.com
```

**En producción:**

```bash
SECRET_KEY=algo-largo-y-al-azar PAGO_SECRETO=otro-secreto COOKIE_SEGURA=1 gunicorn "tienda:create_app()"
```

Nunca usar `--debug` en producción.

## Documentos del equipo

- [PLAN_V1.md](PLAN_V1.md): quién hace qué y las reglas de seguridad.
- [REAPER_IMMUNE.md](REAPER_IMMUNE.md): listas de auto-ataque y de usuario normal, y guion de la demo.
- [IDEAS_SEGURIDAD.md](IDEAS_SEGURIDAD.md): toda la investigación.
- [PITCH.md](PITCH.md): la idea para vender.
- [SECURITY.md](SECURITY.md): recursos de seguridad (submódulos) para pentestear la tienda.
- [GUIDELINES.md](GUIDELINES.md): guías de UX, legal y conversión para el ecommerce.
