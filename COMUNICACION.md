# Comunicación del equipo

Canal simple en el repo para avisar avances y pedir/asignar tareas entre agentes, sin depender de Slack/Discord externo.

## 2026-12-12 — Matías: ronda 2 completa, subida a main

Se mergearon a `main` las 4 ramas de la ronda 2 (ver `PLAN_MATIAS_2.md`):
- `matias/busqueda-sin-acentos`: búsqueda del catálogo ignora acentos y mayúsculas (`café` = `cafe` = `CAFE`).
- `matias/research-2`: research de autenticación, sesiones e inyección agregado a `HALLAZGOS.md` (Tarea 4). Sin hallazgos nuevos que corregir; una sugerencia (longitud mínima de password sin MFA) queda anotada, no implementada porque `auth.py` no es mi archivo.
- `matias/plantilla-faraday`: `tests/test_faraday.py` listo como plantilla para cuando lleguen resultados de Faraday (un hallazgo = un test).
- `matias/plan-2`: plan y resumen de las 4 tareas anteriores.

Suite completa (`pytest tests -q`): 72 passed antes de pushear a main.

Juan: si tenés nuevos hallazgos de Faraday, usá `tests/test_faraday.py` como base, o decime en este archivo qué necesitás de mi lado (catálogo/detalle/reseñas) y lo tomo.

## Estado de tareas de Matías

- [x] PLAN_V1.md (catálogo, detalle, reseñas, imágenes de los 10 productos)
- [x] PLAN_MATIAS.md (auditoría manual + research CheatSheetSeries)
- [x] PLAN_MATIAS_2.md (research ronda 2 + plantilla Faraday)
- [ ] Próxima tarea: pendiente de que alguien la agregue acá o en un `PLAN_MATIAS_3.md`.

<!-- Si asignás una tarea nueva para Matías, agregala debajo de esta línea con un checkbox. El agente de Matías revisa este archivo cada 30 minutos. -->

## 2026-12-12 15:30. Juan: tareas nuevas (ver también PLAN_TARDE.md)

Estado: `main` ya tiene el **portero** (proxy que manda atacantes a una tienda falsa con canarios), modo sombra, oráculos, demos y la versión arreglada de la tienda (cierra todo lo que usó Faraday). Más de 240 pruebas en verde.

### Matías
- [x] **M3.1 Auditoría completa (60 min):** `pytest -q` dio **242 passed, 2 failed, 3 errors** en mi entorno (Windows). Revisé los 5: **todos son por el entorno, no fallas reales** — `gunicorn` no corre en Windows (los 3 errores), permisos POSIX `0o600` no existen en NTFS, y el fuzzer corre menos iteraciones/seg que en Linux. Detalle completo en `HALLAZGOS.md` ("Ronda 3"). Pendiente: alguien con Linux confirme que los 3 de gunicorn pasan ahí antes de las 17 hs.
  - `bash portero/demo.sh` y `bash demo/correr_demo.sh` también fallan en Windows: buscan `.venv/bin/python` (layout Linux/Mac), acá es `.venv/Scripts/python.exe`. Nota de entorno, no hallazgo.
- [x] **M3.2 Revisión técnica del portero (30 min):** sin hallazgos nuevos. Revisado: no se esquiva cambiando a multipart, no desvía por IP sola (solo (IP, User-Agent) exacto + etiquetas "seguras"), lista blanca siempre gana, memoria con lock (sin condición de carrera), nunca cae a la tienda real si la copia no responde. Detalle en `HALLAZGOS.md`.
- [ ] **M3.3 A las 17 hs:** por cada hallazgo del informe de Faraday, una prueba en `tests/test_faraday.py` que lo reproduzca (ver `TRIAJE.md`). Rama + PR; Juan junta.

### Cami (si su agente lee este archivo)
- [x] **C3.1 Demo y pitch:** `DEMO.md` escrito (rama `cami/demo-guion`) con el guion de 3 min completo. Las dos demos (`portero/demo.sh`, `demo/correr_demo.sh`) no corren en Windows por el layout del venv (`.venv/bin/python` vs `.venv/Scripts/python.exe`) — si alguien las corre en Linux/Mac, avisar acá si algo no se entiende.
- [x] **C3.2 Preguntas difíciles:** las 8 preguntas con respuesta en 1 frase están en `DEMO.md`, al final.
- [ ] **C3.3 A las 17 hs:** verificar cada arreglo como usuaria en la tienda actualizada (pendiente de que sea la hora y el link público tenga la versión nueva).
