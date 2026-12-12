# Plan de la primera versión

**Meta:** una tienda que arranca, con las 10 funciones repartidas entre los 3.

**Con qué se hace:** Python + Flask + SQLite, con las páginas armadas en el servidor. Tiene pocas piezas, y las plantillas escapan el texto solas, lo que protege contra XSS.

## Reparto

| Quién | Parte | Qué hace | Sus archivos |
|---|---|---|---|
| **Persona 1 (Juan)** | 50 % | La base del proyecto: estructura, base de datos, sesiones, protección de formularios y plantilla base. Además las funciones **1** (registro, login, logout), **4** (carrito), **5** (cupón), **6** (checkout y pago) y **7** (mis pedidos). | `tienda/__init__.py`, `db.py`, `seguridad.py`, `auth.py`, `carrito.py`, `pedidos.py` |
| **Persona 2 (Matías)** | 25 % | Funciones **2** (catálogo y búsqueda), **3** (detalle de producto) y **9** (reseñas). Cargar 10 productos con imagen. | `tienda/catalogo.py`, `resenas.py` y sus plantillas |
| **Persona 3 (Cami)** | 25 % | Funciones **8** (perfil con dirección) y **10** (panel de admin). Publicar la tienda online. | `tienda/perfil.py`, `admin.py` y sus plantillas |

La numeración es la del archivo `Requisitos`.

## Orden

1. **Juan sube la base que arranca (ya está).** Trae una versión mínima del catálogo y páginas "en construcción" para reseñas, perfil y admin.
2. **Matías y Cami** bajan la base y completan sus archivos.
3. Mientras esperan la base, le preguntan a un mentor **qué pasarela de pago usar y dónde se publica**. La primera versión usa una pasarela simulada.
4. Al final, recorrer la lista de "usuario normal" de [REAPER_IMMUNE.md](REAPER_IMMUNE.md), sección 5.

## Reglas para no pisarnos

- Cada uno toca **solo sus archivos**.
- La base (`db.py`, `seguridad.py`, plantilla base) la cambia solo Juan. Si alguien necesita una tabla o una columna nueva, avisa.
- Commits chicos y seguidos. Hacer `git pull` antes de empezar.

## Reglas de seguridad para todos

1. **Consultas a la base siempre con `?`.** Nunca armar el SQL pegando texto.
2. **Nunca usar `|safe` en las plantillas.** Así el texto del usuario se muestra escapado.
3. **Toda ruta con sesión usa `@login_requerido`.** Las de admin usan `@admin_requerido`.
4. **Toda ruta con un id pregunta "¿es tuyo?"**: `WHERE id = ? AND usuario_id = ?`.
5. **Precio y total salen de la base**, nunca del navegador.
6. **Todo formulario POST lleva `{{ csrf_input() }}`.** Sin eso, el servidor lo rechaza.
7. **Imágenes del admin:** solo jpg, png o webp, con límite de tamaño y nombre al azar.

## Pendiente de confirmar

- La pasarela de pago definida por la organización.
- Dónde se publica la tienda.
