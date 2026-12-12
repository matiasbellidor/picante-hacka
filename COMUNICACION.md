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
