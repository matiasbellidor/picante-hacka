# Guía de pruebas y demo

Cómo probamos la tienda antes del ataque, y cómo contamos la demo.

---

## 1. Técnicas que usamos

| Técnica | Cómo la probamos |
|---|---|
| Oráculo de dueño (datos marcados por usuario) | El usuario A pide el pedido, el perfil y la reseña del usuario B. Tiene que ser rechazado, también al editar y al borrar. |
| Oráculo de consulta SQL | Buscar `O'Brien` y `' OR 1=1--`. Mismo resultado, sin filas de más y sin error. |
| Revisar las respuestas por fugas | Revisar todas las respuestas: no pueden traer contraseñas cifradas, claves, tokens ni errores internos. |
| Marcas plantadas ("canarios") | Cada usuario de prueba tiene un dato único. Si aparece en la respuesta de otro usuario, hay fuga. |
| Trampas dentro de la tienda | Usuario trampa, cupón trampa y rutas trampa que solo anotan. |
| Registro de peticiones interno | Guarda el recorrido del atacante. Nunca una página pública. |
| Comprobar cada arreglo | Por cada arreglo: el ataque tiene que fallar y la compra normal tiene que funcionar. |
| Pruebas de lógica | Cupón repetido, cantidad negativa, precio desde el navegador, admin con usuario común. |

---

## 2. Auto-ataque: qué probar antes de las 14 hs

| Función | Qué probar |
|---|---|
| Registro y login | `' OR 1=1--` en el email. Muchas contraseñas seguidas. El mismo mensaje de error con email o clave mal. |
| Catálogo y búsqueda | Una comilla sola. `<script>alert(1)</script>`. |
| Detalle de producto | Un id que no existe. Un id con letras o con `../`. |
| Carrito | Cantidad negativa o cero. Cantidad mayor al stock. Mandar un precio desde el navegador. |
| Cupón | Usarlo dos veces. Usarlo en dos pestañas a la vez. Inventar un código. |
| Checkout y pago | Cambiar el total. Repetir el aviso de pago. Abrir la página de "gracias" sin pagar. |
| Mis pedidos | Pedir el id de un pedido de otro usuario. |
| Perfil | Mandar `role=admin`. Editar el perfil de otro id. |
| Reseñas | `<script>` en el texto. Publicar sin estar logueado. Borrar la reseña de otro. |
| Admin | Entrar sin sesión. Entrar como cliente. Subir un archivo que no es imagen. |
| Todo el sitio | Pedir `/.env` y `/.git/config`. Provocar un error y ver si muestra detalles. |

## 3. Usuario normal: repetir después de cada arreglo

1. Registrarse y hacer login.
2. Buscar "O'Brien" (con apóstrofo).
3. Agregar 2 productos al carrito.
4. Aplicar un cupón válido.
5. Pagar y ver la orden como "pagada".
6. Ver el pedido en "Mis pedidos".
7. Editar la dirección del perfil.
8. Publicar una reseña con apóstrofo.
9. Como admin: crear un producto con imagen.
10. Cerrar sesión y volver a entrar.

---

## 4. Errores de programación a evitar

1. Armar el SQL pegando texto del usuario.
2. Rutas con id que no preguntan "¿es tuyo?" (pedidos, perfil, reseñas).
3. Responder antes de revisar el login.
4. Mostrar errores internos.
5. Bajar URLs o abrir archivos que elige el usuario.
6. Confiar en precios que manda el navegador.
7. Dejar usuarios de prueba con claves conocidas.

## 5. Registro de peticiones dentro de la tienda

Qué guardar de cada petición: hora, IP, sesión, usuario, método, ruta, parámetros, código de respuesta, duración y el cuerpo recortado.

- **Nunca** guardar contraseñas ni tarjetas.
- **Nunca** mostrarlo en una página pública, ni en un panel sin login.

---

## 6. Demo de 3 minutos

| Tiempo | Qué mostrar | Qué decir |
|---|---|---|
| 0:00–0:30 | La tienda | "Faraday entró por acá", y la falla en una frase |
| 0:30–1:15 | El ataque contra la versión vieja, con el dato ajeno resaltado | "Esto vio el atacante" |
| 1:15–2:00 | El cambio en el código, de 3 a 5 líneas | "La causa era X; la cerramos así" |
| 2:00–2:40 | El mismo ataque contra la versión arreglada: rechazado. Después, una compra normal que funciona | "1 de 1 → 0 de 1" |
| 2:40–3:00 | Un límite honesto | Qué sigue |

**Plantilla por cada falla:** falla → así nos atacaron (3 líneas del registro) → causa en el código → cómo se cerró → prueba de que ya no funciona.

**Por si falla el wifi:** las dos versiones (vieja y arreglada) corriendo en la compu, los comandos en un script, y capturas o un video de respaldo.
