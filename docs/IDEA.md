# La idea en 1 minuto

**Un guardia delante de la tienda.** Todas las peticiones pasan primero por un proxy. El proxy revisa cada una y decide a dónde va.

```
Todas las peticiones → Proxy → tienda real   (lo normal)
                             → tienda copia  (lo sospechoso)
```

## Cómo funciona

1. **Todo pasa por el proxy.** Nadie llega directo a la tienda.
2. **El proxy mira 3 cosas:**
   - **Qué escribe:** textos de ataque, como `' OR 1=1` o `<script>`.
   - **Cómo se porta:** muchísimos pedidos por segundo.
   - **Qué busca:** páginas escondidas, como `/.env`.
3. **Cada cosa rara suma puntos.**
4. **Pocos puntos:** pasa a la tienda real. **Muchos puntos:** va a la tienda copia, sin avisarle.
5. **El que cae en la copia se queda ahí.**

## Para qué sirve la copia

La copia tiene el mismo código que la tienda real, pero con datos falsos, y anota todo lo que hace el atacante.

**Si un ataque funciona en la copia, la tienda real tiene esa misma falla.** Así sabemos qué arreglar.

| Lo que hace en la copia | Lo que significa | Qué arreglar en la real |
|---|---|---|
| Escribe `' OR 1=1` en el login y entra | El login tiene inyección SQL | La consulta del login |
| Pide `/pedidos/1`, `/2`, `/3` y los ve todos | Puede ver pedidos de otros | Revisar el dueño de cada pedido |
| Manda precio `1` y la compra pasa | Se puede cambiar el precio | Calcular el precio en el servidor |

También se ponen **datos trampa**: un usuario o una clave falsos. Si alguien los usa, es un ataque seguro.

## Ojo con las reglas de hoy

- Los extras **no suman puntos**, y todo lo que esté online se escanea.
- Si Faraday cae en la copia, **no audita la tienda real**.
- La demo pide mostrar **una falla y cómo se cerró en el código**.

**Propuesta:** primero la tienda, con las 10 funciones bien protegidas. El proxy va después, si sobra tiempo, y en modo "solo mirar y anotar".

Más detalle en [IDEAS_SEGURIDAD.md](IDEAS_SEGURIDAD.md).
