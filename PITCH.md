# Vacuna: la idea para vender

"Vacuna" es un nombre propuesto. Se puede cambiar.

## En una frase

Atacamos nuestra propia tienda en una copia, antes de que llegue el atacante. Cada falla que aparece se arregla en el código y se comprueba sola.

## El pitch de 30 segundos

> Las defensas de hoy ponen un guardia en la puerta: esperan al atacante y lo frenan o lo desvían. Pero ese guardia no ve las fallas más graves de una tienda: cambiar un precio, usar un cupón dos veces o ver el pedido de otro. Y aunque lo desvíe, el primer golpe ya pasó.
>
> Nosotros hacemos lo contrario: **no esperamos al atacante**. Armamos una copia de la tienda con datos falsos y la atacamos nosotros primero, con pruebas automáticas. Cada prueba mira lo que la tienda hizo de verdad: si devolvió datos de otro usuario, o si aceptó un precio que mandó el navegador.
>
> Lo que falla en la copia se arregla en el código. Y cada arreglo se comprueba solo: el ataque tiene que fallar y la compra normal tiene que seguir funcionando.
>
> Es una vacuna: la tienda conoce el ataque antes de que llegue.

## Cómo funciona

1. **La copia.** La misma tienda, con datos falsos y marcados por dueño.
2. **El ataque.** Pruebas automáticas que hacen lo que haría un atacante en las 10 funciones.
3. **El veredicto.** Cada prueba mira lo que la tienda hizo de verdad: ¿devolvió datos de otro?, ¿aceptó un precio del navegador?, ¿mostró un error interno?
4. **El arreglo comprobado.** Se corrige el código y se repite todo. El ataque tiene que fallar y la compra normal tiene que funcionar.

Durante el ataque real, la tienda anota cada petición. Cada ataque de Faraday se convierte en una prueba nueva.

## Por qué es mejor

Comparación con dos proyectos de otra hackathon que parten de la misma idea de la copia ([detalle](REAPER_IMMUNE.md)):

| | Reaper | Immune | Vacuna |
|---|---|---|---|
| Cuándo actúa | Cuando llega el atacante | Cuando llega el atacante | **Antes** |
| ¿Ve fallas de lógica? (precio, cupón, pedidos ajenos) | No | No | **Sí** |
| ¿Evita el primer golpe? | No, lo dicen ellos | Solo si marca el pedido como sospechoso | **Sí, en lo que se probó** |
| Qué agrega online | Proxy, copia y panel | Gateway y clon | **Nada** |
| ¿Comprueba el arreglo? | Lo propone; decide una persona | Sí, con 5 validaciones | **Sí: ataque falla y compra normal pasa** |

## Preguntas difíciles

**"¿Y el proxy que desvía a la copia?"**
Hoy no suma puntos y es otra cosa online para escanear. La copia se queda, pero la usamos nosotros para atacarnos. El proxy puede ser una segunda etapa.

**"¿En qué se diferencia de hacer tests comunes?"**
Son pruebas de ataque, no de funcionamiento. Miran lo que la tienda hace de verdad sobre datos marcados por dueño. Y se alimentan con los ataques reales que quedan en el registro.

**"¿Qué no cubre?"**
Los ataques que no se nos ocurrió probar. Por eso la tienda anota todo: lo que encuentre Faraday pasa a ser una prueba nueva.

**"¿Cuánto tarda?"**
La primera versión, cerca de una hora, con la tienda ya funcionando.

## Límites, dichos de frente

- **Todavía no está construido.** No hay números propios para mostrar.
- Solo encuentra lo que probamos.
- No engaña al atacante en vivo, como hacen Reaper e Immune.
