# Guion de la demo (3 minutos)

"Cerrar sesión no cerraba la sesión."

## 0:00–0:30 — El problema

En cualquier tienda online, cuando alguien cierra sesión espera que esa sesión quede cerrada de verdad. Si no es así, cualquiera que haya tenido acceso a tu cookie (red wifi insegura, una compu compartida, malware) puede seguir entrando a tu cuenta aunque vos hayas apretado "cerrar sesión" y creas que estás afuera.

Lo encontramos atacándonos a nosotros mismos, no nos lo avisó nadie de afuera.

## 0:30–1:30 — El ataque

Paso a paso, con la versión vieja (antes del arreglo), usando `demo/ataque_cookie.py`:

1. Un usuario normal se registra y hace login.
2. Guardamos una copia de la cookie `session` (en el navegador: F12 → Aplicación → Cookies).
3. El usuario hace logout (el navegador borra su propia cookie).
4. Pegamos la cookie **vieja**, la que guardamos en el paso 2, en una sesión nueva y pedimos `/perfil`.
5. Con el código viejo: **responde 200 con los datos de la cuenta** — la sesión "cerrada" seguía funcionando.

Causa: Flask firma la sesión en una cookie del lado del cliente. `session.clear()` en el logout le dice al navegador que mande una cookie vacía la próxima vez, pero no invalida la cookie anterior si alguien ya se la guardó.

## 1:30–2:30 — El arreglo

Agregamos un contador por usuario, `ver_sesion`, en la tabla `usuarios`:

- Cada login guarda el valor actual de `ver_sesion` dentro de la cookie firmada.
- Cada logout **incrementa** `ver_sesion` en la base.
- En cada pedido, `usuario_actual()` compara el número de la cookie con el de la base: si no coinciden, la sesión quedó vieja y se trata como no logueado.

Con esto, cualquier cookie copiada **antes** de un logout deja de servir en el momento en que ese logout ocurre, sin tener que esperar que la cookie expire.

## 2:30–3:00 — La prueba

- `tests/test_auditoria.py::test_logout_anula_la_cookie_copiada`: repite exactamente el ataque del paso anterior. **Falla con el código viejo (commit `9c4fb63`) y pasa con el código actual.**
- La compra normal sigue funcionando igual: login, agregar al carrito, cupón, pagar y ver el pedido — ningún paso cambió para un usuario real.
- Además, el **portero** (el proxy que desvía atacantes a una tienda falsa) corrido en modo sombra sobre el registro real del ataque de Faraday hubiera desviado **11 de 12 ataques exitosos, con 0 jueces desviados**. Importante decirlo con honestidad: esto es una **repetición del registro guardado**, no un ataque en vivo durante la demo.

---

## Preguntas difíciles de un jurado técnico

1. **"¿Por qué no usaron sesiones del lado del servidor (Redis, base) directamente, en vez de este contador?"**
   Porque agregar un store de sesiones es un cambio más grande e innecesario para este caso: un contador por usuario arregla exactamente el problema (invalidar sesiones viejas) sin tocar la arquitectura de Flask ni sumar una dependencia nueva.

2. **"¿Qué pasa si alguien le roba la cookie y la usa ANTES de que la víctima haga logout?"**
   Ahí no estamos protegidos, y ningún mecanismo de sesión lo evita solo: lo que mitiga ese caso es HTTPS (evita robarla en tránsito) y `HttpOnly`/`Secure` en la cookie (evita robarla por XSS o en conexión no cifrada), que ya están puestos en `seguridad.py`.

3. **"¿Por qué el portero está en modo sombra y no activo en producción?"**
   Porque todavía no tuvimos tiempo de bancar un falso positivo real (desviar a un cliente normal) en vivo frente al jurado. Sombra deja ver qué haría el portero sin arriesgar nada; es el paso previo responsable antes de activarlo.

4. **"¿Cómo evitan que el portero mande a un juez a la tienda falsa por error?"**
   Solo desvía con señales "seguras" (SQLi, XSS, path traversal, rutas trampa, ids gigantes, scanners conocidos) — señales dudosas como una IDOR o un precio raro solo se anotan, nunca desvían. Además hay una lista blanca de IPs que nunca se desvían, y el marcado es por (IP + User-Agent), no por IP sola, para no arrastrar a alguien que comparte wifi con un atacante.

5. **"¿El portero puede esquivarse mandando el ataque de otra forma (multipart en vez de form urlencoded, por ejemplo)?"**
   Lo pensamos: el portero parsea el cuerpo multipart igual que Flask lo hace (`request.form`), así que cambiar el `Content-Type` del ataque no lo esconde. Lo revisamos a mano (M3.2) sin encontrar un bypass evidente, pero no corrimos un fuzzer dedicado contra el portero mismo.

6. **"¿Qué pasa si la tienda falsa (copia) se cae?"**
   El portero no tiene fallback a la tienda real "por las dudas": si el destino elegido no responde, devuelve un error genérico (502) y lo anota. Nunca manda a la real a un atacante ya marcado, para no arriesgar datos reales.

7. **"El precio y la cantidad, ¿de dónde los toman al pagar?"**
   Siempre de la base de datos, calculados en el servidor. Cualquier precio o cantidad que venga del navegador se ignora; lo probamos a mano (mandar `precio_centavos=1`) y el carrito mostró el precio real.

8. **"¿Qué cobertura de tests tienen hoy?"**
   247 pruebas automáticas en `pytest`, todas en verde, cubriendo IDOR, XSS, CSRF, condición de carrera en checkout, subida de archivos, rate limiting por capas, y ahora el portero (reglas, política, memoria de marcas, oráculos).
