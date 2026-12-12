# Plan de Cami: probar la tienda online y preparar la demo

**Link de la tienda:** https://betting-behind-hip-runs.trycloudflare.com
(corre en la compu de Juan; si no abre, avisale a Juan)

## Cómo trabajamos desde ahora (todos)

1. **Nunca subas directo a `main`.** Cada tarea va en una rama propia:
   ```bash
   git checkout main && git pull
   git checkout -b cami/nombre-de-la-tarea
   ```
2. Antes de subir, corré `pytest -q`. Todas las pruebas tienen que pasar.
3. Subí la rama y abrí un PR:
   ```bash
   git push -u origin cami/nombre-de-la-tarea
   gh pr create --fill
   ```
4. **Juan revisa el PR y lo junta a `main`.** Así no nos pisamos y cada cambio queda probado.

---

## Tarea 1: probar las 10 funciones en el link público (30 min). ¡La más importante!

Usá el celular **y** la compu, como un cliente normal. Si una función falla, son −5 puntos.

| # | Función | Cómo probarla | ¿Anda? |
|---|---|---|---|
| 1 | Registro, login y logout | Crear una cuenta, salir y volver a entrar | |
| 2 | Catálogo y búsqueda | Ver los 10 productos, buscar "mate", filtrar por precio | |
| 3 | Detalle | Abrir un producto: precio, stock e imagen | |
| 4 | Carrito | Agregar 2 productos, cambiar la cantidad, ver el total | |
| 5 | Cupón | `BIENVENIDA10` aplica; `FALSO123` se rechaza | |
| 6 | Pago | Finalizar la compra, pagar y ver el pedido en "pagada" | |
| 7 | Mis pedidos | Con otra cuenta, no se ve tu pedido | |
| 8 | Perfil | Cambiar la dirección y ver que sale en el pedido nuevo | |
| 9 | Reseñas | Escribir una reseña y verla desde otra cuenta | |
| 10 | Admin | Lo prueba Juan (tiene la clave). Vos probá que tu cuenta de cliente **no** entra a `/admin` | |

Anotá el resultado en un **issue de GitHub** (no hace falta PR): https://github.com/matiasbellidor/picante-hacka/issues/new

---

## Tarea 2: guion de la demo de 3 minutos (40 min)

A las 21 hs mostramos **"una falla y cómo la cerramos"**. Proponemos esta:

> **"Cerrar sesión no cerraba la sesión."** Si alguien copiaba tu cookie, podía seguir entrando a tu cuenta aunque vos salieras. La encontramos atacándonos a nosotros mismos.
> Arreglo: un contador por usuario que sube en cada logout e invalida las cookies viejas.
> Prueba: `tests/test_auditoria.py`. Falla con el código viejo y pasa con el nuevo.

Escribí `DEMO.md` (en una rama y PR) con:
1. **0:00–0:30, el problema.** Una frase y por qué importa en una tienda.
2. **0:30–1:30, el ataque.** Qué hace el atacante, paso a paso (lo podés probar en el link con F12 → Aplicación → Cookies).
3. **1:30–2:30, el arreglo.** Las líneas que cambiaron, explicadas en simple.
4. **2:30–3:00, la prueba.** El ataque ahora falla y la compra normal sigue andando.

Si a las 17 hs Faraday encuentra algo más grave, cambiamos la falla de la demo por esa.

---

## Tarea 3: mejorar lo que vea el jurado (si sobra tiempo)

Rama `cami/estilos`. **Solo CSS y textos de las plantillas, nada de Python.**
- Que el carrito y "Mis pedidos" se vean prolijos, como tu perfil.
- Los mensajes de error tienen que ser amables y **nunca mostrar detalles técnicos**.
- No uses `|safe` en las plantillas ni scripts externos (CDN): el escaneo lo marca.
