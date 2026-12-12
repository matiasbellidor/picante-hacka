# Demo del portero (en vivo, ~65 segundos)

Script: `portero/demo.sh`. Corre solo, con pausas cortas, y cuenta la historia en 5 pasos.

## Antes de empezar

```bash
# Desde la raíz del repo (necesita flask, gunicorn y pytest: requirements.txt)
bash portero/demo.sh
# Con otro entorno de Python:
VENV=/ruta/al/venv bash portero/demo.sh
# Más rápido (sin pausas), para ensayar:
DEMO_PAUSA=0 bash portero/demo.sh
```

- Agrandar la letra de la terminal (Ctrl + Shift + "+") y fondo oscuro.
- Todo queda en `127.0.0.1`, con puertos libres que elige el sistema. No toca las bases ni
  los registros del repo: usa una carpeta temporal que se borra al terminar.
- El atacante es otra IP local (`curl --interface 127.0.0.2`): el portero usa la IP de la
  conexión (`PORTERO_PROXIES=0`), así que no hace falta ningún header.
- Al terminar (o con Ctrl+C) se apagan las tres tiendas solas.
- Colores: **verde = tienda REAL**, **rojo = tienda COPIA**.

## Qué decir en cada paso

**1. Levantamos todo** (aparecen las tres direcciones)
> "Tenemos la tienda real, una copia igual pero con datos inventados, y adelante un portero.
> Todos los visitantes entran por el portero."

**2. Un cliente normal compra** (todo en verde)
> "Laura entra, se registra, busca un mate, lo agrega al carrito y compra. Todo lo verde fue a
> la tienda real. El portero no molesta a los clientes: su compra quedó guardada de verdad."

**3. Llega un atacante** (todo en rojo)
> "Ahora llega alguien desde otra dirección. Busca claves en `/.env`, prueba una inyección SQL,
> intenta ver el pedido de otro. Desde el primer truco, el portero lo manda a la copia, y ahí se
> queda. Los 'clientes' que encuentra son inventados: en la base real no existen. Nunca llegó a
> la compra de Laura."

**4. Su truco se vuelve una prueba**
> "Todo lo que hizo el atacante quedó grabado. Con eso armamos pruebas automáticas y las
> corremos contra la tienda real. Pasan todas: la tienda aguanta esos ataques. Y si un día una
> falla, ya sabemos exactamente qué arreglar."

**5. Cierre**
> "El ladrón cree que nos roba, pero nos está enseñando dónde reforzar."

## Salida real (sin colores)

Corrida del 2026-12-12, 65 segundos con las pausas por defecto:

```

════════════════════════════════════════════════════════════
  1. LEVANTAMOS LA TIENDA REAL, LA COPIA Y EL PORTERO
════════════════════════════════════════════════════════════

  ■ Tienda REAL   http://127.0.0.1:41453   (clientes de verdad)
  ■ Tienda COPIA  http://127.0.0.1:60619   (datos falsos, graba todo)
  ■ PORTERO       http://127.0.0.1:60895   (todos entran por acá)
  Todo en 127.0.0.1: nada queda expuesto a la red.

════════════════════════════════════════════════════════════
  2. UN CLIENTE NORMAL COMPRA   (IP 127.0.0.1)
════════════════════════════════════════════════════════════

  Entra a crear su cuenta                  [200]  → REAL ✔
  Se registra                              [302]  → REAL ✔
  Busca "mate"                             [200]  → REAL ✔
  Mira el producto                         [200]  → REAL ✔
  Pone su dirección                        [200]  → REAL ✔
  Guarda la dirección                      [302]  → REAL ✔
  Agrega un mate al carrito                [302]  → REAL ✔
  Mira su carrito                          [200]  → REAL ✔
  Confirma la compra                       [302]  → REAL ✔

  El cliente hizo 9 pasos y los 9 fueron a la tienda REAL.
  Su compra quedó en la base real (pedidos: 1).

════════════════════════════════════════════════════════════
  3. LLEGA UN ATACANTE   (IP 127.0.0.2)
════════════════════════════════════════════════════════════

  Busca claves en /.env                    [404]  → COPIA ✘
  Prueba inyección: ' OR 1=1--             [200]  → COPIA ✘
  Intenta ver el pedido /pedidos/1         [302]  → COPIA ✘
  Busca clientes en reseñas (prod. 3)      [200]  → COPIA ✘
  Busca clientes en reseñas (prod. 4)      [200]  → COPIA ✘
  Busca clientes en reseñas (prod. 9)      [200]  → COPIA ✘

  Todo lo del atacante fue a la COPIA.
  Los "clientes" que vio: Ana Demo, Pedro Falso, Tomás Prueba
  En la base real hay 0 de esas personas: son inventadas (@ejemplo.invalid).
  La compra de Laura nunca estuvo a su alcance.

════════════════════════════════════════════════════════════
  4. SU TRUCO SE VUELVE UNA PRUEBA
════════════════════════════════════════════════════════════

  Convertimos lo que hizo el atacante en pruebas automáticas:
  2 ataques únicos -> test_ataques_de_la_demo.py

  Y las corremos contra la tienda REAL:
  2 passed in 0.47s
  ✔ La tienda real aguanta cada truco del atacante.

════════════════════════════════════════════════════════════
  5. CIERRE
════════════════════════════════════════════════════════════

  "El ladrón cree que nos roba,
   pero nos está enseñando dónde reforzar."

  (apagando real, copia y portero...)
```

Notas:
- `[302]` en "Se registra", "Guarda la dirección", etc. es normal: la tienda redirige después
  de cada formulario. En "Intenta ver el pedido /pedidos/1" la copia lo manda al login.
- Las pruebas generadas usan la tienda real con una base nueva de prueba (como
  `tests/test_desde_ataques.py`), no la tienda en producción.
