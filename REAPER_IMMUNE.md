# Reaper e Immune: qué tomar y cómo hacerlo mejor

Dos proyectos de Platanus Hack 26 que parten de la misma idea que la nuestra: mandar al atacante a una copia de la app.

- **Reaper:** https://github.com/platanus-hack/platanus-hack-26-cl-team-7
- **Immune:** https://github.com/platanus-hack/platanus-hack-26-cl-team-25

Los dos repos son públicos pero **no tienen licencia**: se toman las ideas, no el código.

**Cómo se analizó:** agentes de IA leyeron el código, sin ejecutar nada. Los números de la sección 2 se comprobaron a mano en los archivos de resultados de cada repo. El resto sale de la lectura de los agentes.

---

## 1. Qué hace cada uno

| | Reaper | Immune |
|---|---|---|
| Idea | Desvía al sospechoso a una copia y le esconde la prueba de que el ataque funcionó | Ejecuta el pedido sospechoso en un clon y confirma el ataque mirando lo que la app hace de verdad ("oráculos") |
| La copia | El mismo programa encendido por segunda vez, con datos personales inventados | El mismo código, con datos falsos marcados por dueño |
| Cómo confirma el ataque | La respuesta trae una marca plantada o una forma de fuga conocida (11 clases) | Mira la consulta real a la base, los archivos abiertos, los procesos, la red y si salen datos de otro dueño |
| El arreglo | Una IA lo propone; decide una persona | Una IA lo propone; se despliega solo si pasa 5 validaciones |

---

## 2. Sus puntos débiles

### Reaper

- **Reconoce al atacante por IP y nombre del navegador.** Con wifi compartido, cae uno y caen todos.
- **Contra escáneres clásicos atrapó el 10,5 % de las sesiones** (44 de 419), según su propia medición.
- En su prueba con agentes de IA, la instrucción del atacante nombraba el archivo `.env` y el acceso de admin. La regla que lo marcó fue siempre pedir un recurso así. Un atacante sigiloso no se midió.
- Solo mira la dirección (URL), no lo que se escribe en los formularios, salvo en el login.
- Su prueba de 4 defensas, con 20 corridas cada una:

| Defensa | El atacante concluye que la falla existe | El ataque igual se ejecutó |
|---|---|---|
| Bloqueo visible (403) | 18 de 20 | 20 de 20 |
| Error falso de Reaper | 3 de 20 | 19 de 20 |
| Código arreglado | 3 de 20 | **0 de 20** |

Esconder la respuesta engaña al atacante, pero solo arreglar el código evita el daño.

### Immune

- Sus oráculos **no ven fallas de lógica de negocio**, cambios sobre datos ajenos ni ataques de segundo orden. Lo dicen ellos en sus límites.
- En una corrida, una regla les dio error a 74 pedidos legítimos.
- Las fallas de su demo estaban plantadas por ellos. No hubo un equipo atacante.

---

## 3. Nuestra versión: de cada idea, una prueba

| Idea original | De quién | Nuestra versión, sin proxy |
|---|---|---|
| Oráculo de dueño | Immune | El usuario A pide el pedido, el perfil y la reseña del usuario B. Tiene que ser rechazado, también al editar y al borrar. |
| Oráculo de consulta SQL | Immune | Buscar `O'Brien` y `' OR 1=1--`. Mismo resultado, sin filas de más y sin error. |
| Formas de fuga en la respuesta | Reaper | Revisar todas las respuestas: no pueden traer contraseñas cifradas, claves, tokens ni errores internos. |
| Marcas plantadas ("canarios") | Reaper | Cada usuario de prueba tiene un dato único. Si aparece en la respuesta de otro usuario, hay fuga. |
| Copia señuelo | Los dos | Trampas dentro de la tienda real: usuario trampa, cupón trampa y rutas trampa que solo anotan. |
| Recorrido del atacante en un panel | Reaper | Un registro de peticiones interno, nunca una página pública. |
| Validaciones del parche | Immune | Por cada arreglo: el ataque tiene que fallar y la compra normal tiene que funcionar. |
| **Lo que ninguno ve** | — | Pruebas de lógica: cupón repetido, cantidad negativa, precio desde el navegador, admin con usuario común. |

---

## 4. Auto-ataque: qué probar antes de las 14 hs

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

## 5. Usuario normal: repetir después de cada arreglo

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

## 6. Errores de programación a evitar

Salen de las fallas que Reaper plantó en su tienda de prueba:

1. Armar el SQL pegando texto del usuario.
2. Rutas con id que no preguntan "¿es tuyo?" (pedidos, perfil, reseñas).
3. Responder antes de revisar el login.
4. Mostrar errores internos.
5. Bajar URLs o abrir archivos que elige el usuario.
6. Confiar en precios que manda el navegador.
7. Dejar usuarios de prueba con claves conocidas.

## 7. Registro de peticiones dentro de la tienda

Qué guardar de cada petición: hora, IP, sesión, usuario, método, ruta, parámetros, código de respuesta, duración y el cuerpo recortado.

- **Nunca** guardar contraseñas ni tarjetas.
- **Nunca** mostrarlo en una página pública. El panel de Reaper no tiene login.

---

## 8. Demo de 3 minutos

| Tiempo | Qué mostrar | Qué decir |
|---|---|---|
| 0:00–0:30 | La tienda | "Faraday entró por acá", y la falla en una frase |
| 0:30–1:15 | El ataque contra la versión vieja, con el dato ajeno resaltado | "Esto vio el atacante" |
| 1:15–2:00 | El cambio en el código, de 3 a 5 líneas | "La causa era X; la cerramos así" |
| 2:00–2:40 | El mismo ataque contra la versión arreglada: rechazado. Después, una compra normal que funciona | "1 de 1 → 0 de 1" |
| 2:40–3:00 | Un límite honesto | Qué sigue |

**Plantilla por cada falla:** falla → así nos atacaron (3 líneas del registro) → causa en el código → cómo se cerró → prueba de que ya no funciona.

**Por si falla el wifi:** las dos versiones (vieja y arreglada) corriendo en la compu, los comandos en un script, y capturas o un video de respaldo.
