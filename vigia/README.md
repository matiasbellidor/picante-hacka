# vigia: reglas para detectar ataques

**Estado: a medio hacer.** Solo están las reglas. No hay proxy y no bloquea nada.

## Qué hace

Mira una petición o una respuesta y devuelve "hallazgos". Cada hallazgo trae el tipo de ataque, la gravedad, una explicación simple y cómo arreglarlo en el código.

## Para qué sirve hoy

Para etiquetar un registro de peticiones dentro de la tienda y ver qué intentó Faraday.

## Qué detecta

- **En la petición:** inyección SQL, XSS, lectura de archivos con `../`, inyección de comandos, SSRF, archivos sensibles (`/.env`, `/.git`), herramientas de ataque (sqlmap, nikto), precio o cantidad manipulados, intento de volverse admin, token JWT sin firma.
- **En la respuesta:** errores de base de datos, errores internos, contraseñas o claves filtradas, XSS confirmado.
- **En el comportamiento:** fuerza bruta en el login, recorrer ids de otros usuarios, demasiadas peticiones.

## Probarlo

```
python3 probar_reglas.py
```

Corre 24 comprobaciones: ataques que se tienen que marcar y pedidos normales que no. No necesita instalar nada.

## Límites

- Son patrones de texto. Se esquivan disfrazando el ataque.
- Pueden marcar un pedido normal. Sirven para anotar, no para bloquear.
- No reemplazan arreglar el código.
