# Plan de Matías — ronda 3 (pre-ataque de Faraday)

Basado en `GUIA_PRUEBAS.md` y `TRIAJE.md`. Faraday ataca de 14 a 17 hs. Esta ronda es la última pasada de auto-ataque sobre mis funciones (catálogo, búsqueda, detalle de producto, reseñas) antes de esa ventana, y deja todo listo para triage rápido durante/después del ataque.

## Tareas

1. **Repetir la lista de auto-ataque de `GUIA_PRUEBAS.md` §2** sobre catálogo, búsqueda, detalle y reseñas con el código actual de `main` (después de los merges de la ronda 2):
   - Una comilla sola y `<script>alert(1)</script>` en la búsqueda.
   - Id de producto que no existe, con letras, o con `../`.
   - `<script>` en el texto de una reseña; publicar sin estar logueado; borrar la reseña de otro.
2. **Confirmar que la lista de usuario normal (`GUIA_PRUEBAS.md` §3) sigue funcionando** para los pasos que tocan mis funciones: buscar "O'Brien", ver detalle, publicar reseña con apóstrofo.
3. **Revisar `tests/test_faraday.py`**: seguir vacío (es la plantilla), pero confirmar que sigue colectando sin error y que el comando `flask --app tienda ataques --resumen` sigue funcionando, para no perder tiempo a las 17 hs.
4. **Dejar anotado en `HALLAZGOS.md`** cualquier cosa nueva que aparezca en esta pasada (si no aparece nada, anotar "sin hallazgos nuevos — ronda 3").

## Regla

Una falla = una prueba = una rama = un PR (regla de `TRIAJE.md`). No tocar archivos de otros sin avisar.
