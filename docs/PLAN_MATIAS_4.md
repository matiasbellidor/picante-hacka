# Plan de Matías: ronda 4 (30 minutos, con varios agentes en paralelo)

**Objetivo:** dejar todo a prueba de jurado antes de la entrega.
**Cómo:** copiá el prompt de abajo en tu Claude Code, dentro del repo, con `main` actualizado (`git pull`).

---

## Prompt para pegar

```
Estamos en la hackathon; la entrega es en 30 minutos. Repo picante-hacka, rama main actualizada.
Leé PLAN_MATIAS_4.md, RESPUESTA_FARADAY.md y DESPLIEGUE.md.

Lanzá 5 agentes en paralelo. Cada uno trabaja en su propio worktree y en su propia rama
(matias/r4-<letra>). Cada agente toca SOLO los archivos de su tarea.
Plazo de cada agente: 20 minutos. Después de cada cambio, corré
`pytest -q tests/<su archivo>`. Al final, corré la suite completa con `pytest -q`.
Los test_fuzz_* pueden dar rojo por tiempo si la máquina está cargada: corrélos solos para confirmar.

Reglas:
- No subas secretos, IPs ni datos reales.
- No menciones herramientas de IA en el código.
- Commits en español.
- Una rama y un PR por tarea, contra main.
- NO toques la tienda online ni su link.

A) Revisión Faraday (archivo nuevo: docs/CHEQUEO_FARADAY.md)
   - Para cada uno de los 16 hallazgos del informe (ver RESPUESTA_FARADAY.md), encontrá la
     prueba que lo cubre en tests/.
   - Corré solo esa prueba y anotá: número | hallazgo | prueba | ¿pasa?
   - Si algún hallazgo no tiene prueba, escribila en tests/test_faraday.py.

B) Reseñas solo de compradores (tu zona: reseñas)
   - Hoy cualquier usuario logueado puede reseñar un producto que nunca compró.
   - Regla nueva: solo puede reseñar quien tiene un pedido PAGADO con ese producto.
     Si no, mostrar un mensaje amable.
   - Prueba en tests/test_resenas_compradores.py: no comprador → rechazado;
     comprador → aceptado; sin login → login.
   - Ajustá las pruebas viejas de reseñas que se rompan (que compren primero).

C) Demo a prueba de fallas (archivos: demo/correr_demo.sh, demo/README.md)
   - Puertos por variable (DEMO_PUERTO_VIEJO y DEMO_PUERTO_NUEVO; por defecto, los de hoy).
   - `curl --max-time 3` en la función esperar(): hoy se cuelga si el puerto está ocupado.
   - Pausa con Enter entre pasos (se apaga con DEMO_SIN_PAUSA=1).
   - VULNERABLE en rojo y PROTEGIDO en verde.
   - Grabá la salida en demo/salida_ejemplo.txt como plan B.

D) Fuzz sin rojos falsos (archivos: tests/test_fuzz_rutas.py, tests/test_fuzz_reglas.py)
   - Hoy exigen una cantidad fija de combinaciones en un tiempo fijo, y fallan si la máquina
     está lenta.
   - Cambialo para que el mínimo dependa del tiempo real disponible, o que se ejecute una
     cantidad fija de combinaciones con un tiempo máximo amplio.
   - Que nunca den rojo solo por lentitud, pero sí si aparece un problema.

E) README de una pantalla (archivos: README.md y carpeta docs/)
   - Arriba de todo: qué es (tienda más portero, en 3 líneas), cómo correrlo
     (pip install -r requirements-dev.txt; flask init-db; flask run; pytest -q) y cómo
     verificar un despliegue (scripts/verificar_despliegue.py).
   - Tabla OWASP Top 10: riesgo | cómo lo frenamos | prueba que lo demuestra.
   - Mové los PLAN_*.md y los archivos de notas a docs/ con `git mv`.
   - No muevas README.md, RESPUESTA_FARADAY.md ni DESPLIEGUE.md.

Al final, respondé en español simple:
- qué hizo cada agente;
- cuántas pruebas pasan;
- el link de cada PR.
```

---

## Después del prompt

Avisale a Juan en `COMUNICACION.md` con los links de los PR. Juan revisa y junta.
