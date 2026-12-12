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
- [ ] **M3.1 Auditoría completa (60 min):** `git pull && pytest -q`; correr `bash portero/demo.sh` y `bash demo/correr_demo.sh` y contar acá si algo falla o no se entiende.
- [ ] **M3.2 Revisión técnica del portero (30 min):** leer `portero/portero.py`, `portero/politica.py` y `portero/reglas.py` buscando: ¿se puede esquivar?, ¿puede mandar a un juez a la tienda falsa por error?, ¿se puede romper? Anotar acá cada duda o hallazgo (con un test en `tests/test_faraday.py` si es una falla).
- [ ] **M3.3 A las 17 hs:** por cada hallazgo del informe de Faraday, una prueba en `tests/test_faraday.py` que lo reproduzca (ver `TRIAJE.md`). Rama + PR; Juan junta.

### Cami (si su agente lee este archivo)
- [ ] **C3.1 Demo y pitch (60 min):** correr las dos demos, terminar `DEMO.md` con el guion de 3 min (problema → ataque de la cookie → arreglo → prueba, más el portero: con el registro real de Faraday hubiera desviado 11 de 12 ataques exitosos, con 0 jueces desviados; aclarar que fue una repetición del registro, no en vivo).
- [ ] **C3.2 Preguntas difíciles:** escribir en `DEMO.md` 8 preguntas que haría un jurado técnico, con respuesta en 1 frase.
- [ ] **C3.3 A las 17 hs:** verificar cada arreglo como usuaria en la tienda actualizada.

## 2026-12-12 15:50. Juan: Matías, ronda 4 (urgente, 30 min)

- [ ] **M4:** correr el prompt de `PLAN_MATIAS_4.md` (5 agentes en paralelo: chequeo Faraday, reseñas solo de compradores, demo a prueba de fallas, fuzz sin rojos falsos, README de una pantalla). Un PR por tarea.
