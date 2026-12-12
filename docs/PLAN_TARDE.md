# Plan de la tarde

## 1. Cómo estamos

La versión nueva (rama `main`) tiene:

- **Portero:** está adelante de la tienda. Los clientes normales pasan a la tienda real. Los atacantes seguros van a una tienda falsa.
- **Tienda falsa:** una copia con datos inventados. Ahí el atacante no puede robar nada real y grabamos lo que hace.
- **Canarios:** datos trampa. Si alguien los usa, sabemos que es un atacante.
- **Modo sombra:** el portero solo mira y anota, sin desviar a nadie. Sirve para probarlo sin riesgo.
- **Oráculos:** revisan cosas que nunca deberían pasar (por ejemplo, un pedido pagado sin pagar).
- **Demos:** scripts que muestran un ataque y cómo lo frenamos.
- **247 pruebas automáticas**, todas en verde.

**Importante:** la tienda online sigue con la **versión vieja hasta las 17**. Los arreglos nuevos todavía no están en el link público.

## 2. Tareas para Matías

1. Auditoría completa:
   - `git pull`
   - `pytest -q` (tiene que dar todo en verde)
2. Probar las 10 funciones en el link público, como si fueras juez. Anotar ✅ o ❌ en cada una:
   1. Registro, login, logout y volver a entrar.
   2. Catálogo con 10 productos y búsqueda que encuentra.
   3. Detalle de producto: precio, stock e imagen.
   4. Carrito: agregar, cambiar cantidad, quitar; el total lo calcula el servidor.
   5. Cupón: uno bueno descuenta, uno inventado se rechaza.
   6. Checkout con pago sandbox: el pedido pasa a "pagada" solo con confirmación del servidor.
   7. Mis pedidos: cada cliente ve solo los suyos.
   8. Perfil: cambiar la dirección y verla en el pedido.
   9. Reseñas: un cliente logueado publica y otro la ve.
   10. Admin: alta, edición y borrado de productos (con imagen), cambiar precios y ver todos los pedidos; un cliente no entra.
3. **A las 17:** escribir **una prueba por cada hallazgo de Faraday** (lista en `TRIAJE.md`). Usar la plantilla de `tests/test_faraday.py`.

## 3. Tareas para Cami

1. Correr en tu compu:
   - `bash portero/demo.sh`
   - `bash demo/correr_demo.sh`

   Contar si se entienden o qué confunde.
2. Terminar `DEMO.md` con el guion de **3 minutos**:
   1. **Problema:** una tienda online recibe ataques todo el tiempo.
   2. **Ataque:** robar la cookie de sesión y seguir entrando después del logout.
   3. **Arreglo:** al cerrar sesión, la cookie copiada deja de servir.
   4. **Prueba + portero:** la prueba automática lo confirma, y el portero desvió 11 de 12 ataques con 0 jueces desviados. Decirlo con honestidad: **fue una repetición del registro**, no un ataque en vivo.
3. **A las 17:** verificar cada arreglo como usuaria (entrar, comprar, cerrar sesión, etc.).

## 4. Cómo trabajamos

- Cada uno en **su propia rama** y abre un **PR**.
- **Juan junta** los PR en `main`.
- Nadie sube directo a `main`.
