# Plan de Matías (2ª ronda): preparar el ataque de Faraday y seguir auditando

> **Estado (hecho en local, sin pushear):** las 4 tareas de abajo están completas.
> No se subió nada al repo porque el equipo no puede pushear desde las 12:30.
> Queda en 4 ramas locales listas para abrir PR cuando se retome:
> `matias/busqueda-sin-acentos`, `matias/research-2`, `matias/plantilla-faraday`
> y esta misma rama (`matias/plan-2`). Ver el resumen para Juan al final de este archivo.

## Cómo trabajo desde ahora (regla del equipo, ver PLAN_CAMI.md)

1. **Nunca subir directo a `main`.** Cada tarea en su rama:
   ```bash
   git checkout main && git pull
   git checkout -b matias/nombre-de-la-tarea
   ```
2. Antes de subir: `pytest -q` tiene que dar todo en verde.
3. Subir la rama y abrir un PR:
   ```bash
   git push -u origin matias/nombre-de-la-tarea
   gh pr create --fill
   ```
4. Juan revisa y junta a `main`.

---

## Tarea 1: probar mis funciones en el link público (20 min)

**Link de la tienda:** https://betting-behind-hip-runs.trycloudflare.com (corre en la compu de Juan)

| # | Función | Cómo probarla | ¿Anda? |
|---|---|---|---|
| 2 | Catálogo y búsqueda | Ver los 10 productos con su imagen propia, buscar "mate", filtrar por precio mínimo/máximo, ordenar | ✅ (10 productos, búsqueda "mate" trae 2) |
| 3 | Detalle | Precio, stock e imagen de cada producto | ✅ (`/productos/1` da 200 con precio/stock/imagen) |
| 9 | Reseñas | Publicar una reseña, verla desde otra cuenta | ✅ (publicada y visible para otra sesión) |

Encontré, probando la búsqueda en el link público, que "cafe" (sin tilde) todavía no encuentra "Café molido 500 g" — es exactamente lo que arreglé en la rama `matias/busqueda-sin-acentos` (el link público corre una versión de `main` anterior a ese arreglo, así que es esperado).

No hice el issue de GitHub porque no puedo pushear/crear nada en el repo remoto ahora; queda anotado acá para pasarlo apenas se retome.

---

## Tarea 2: repasar HALLAZGOS.md contra la base actual (20 min)

Los hallazgos A y B de la ronda anterior (id gigante → 500, cookie de sesión viva tras logout) ya los arregló Juan en `95ceaf8`. Confirmar que siguen arreglados contra el código de `main` actual:

```bash
git checkout main && git pull
pytest -q tests/test_auditoria.py -k "ids_gigantes or logout_anula"
```

Si algo volvió a romperse, abrir rama `matias/hallazgo-x-regresion`, escribir la prueba que lo prueba y avisar al equipo antes de tocar el código de otro.

**Resultado:** los dos siguen pasando (`2 passed`). Sin regresión.

---

## Tarea 3: preparar la plantilla de hallazgos de Faraday (30 min)

Faraday ataca de 14 a 17 hs (ver TRIAJE.md). Para no perder tiempo a las 17:00, preparar de antemano en una rama propia:

- Rama `matias/plantilla-faraday`.
- Crear `tests/test_faraday.py` vacío, con el import de los helpers de `conftest.py` y un comentario-plantilla (ver el ejemplo de TRIAJE.md sección 4), listo para que cualquiera agregue una prueba por hallazgo sin tener que armar el esqueleto bajo presión.
- Probar una vez el comando de resumen de ataques con un archivo de prueba, para no descubrir recién a las 17 hs si falta un flag:
  ```bash
  flask --app tienda ataques --archivo instance/registro.jsonl --resumen
  ```
- PR chico, solo ese archivo.

**Resultado:** `tests/test_faraday.py` creado en la rama `matias/plantilla-faraday`, con los imports de `conftest.py` y la plantilla comentada. Probé `flask --app tienda ataques --archivo instance/registro.jsonl --resumen` contra un registro de prueba: funciona.

---

## Tarea 4: seguir el research de temas nuevos (30 min, si sobra tiempo)

Usar las guías de `security-skills/` que todavía no se revisaron a fondo:

| Tema | Guía | Qué mirar en nuestro código |
|---|---|---|
| Autenticación | `security-skills/CheatSheetSeries/cheatsheets/Authentication_Cheat_Sheet.md` | `tienda/auth.py`: política de contraseñas, mensajes de error, límite de intentos |
| Inyección NoSQL/SQL avanzada | `security-skills/PayloadsAllTheThings/SQL Injection/` | Confirmar que ningún `execute(f"..."` se coló en los módulos nuevos (`perfil.py`, `registro.py`) |
| Prompt injection / agentes | `security-skills/CheatSheetSeries/cheatsheets/` (buscar "AI" o "LLM" si existe) | No aplica directo a esta tienda (no usa IA), anotar igual por si se agrega algo con IA después |

Anotar cualquier hallazgo nuevo en `HALLAZGOS.md`, agregando una fila a la tabla existente (no reescribir lo que ya hay).

**Resultado:** agregado en la rama `matias/research-2`. Un hallazgo de sugerencia (Hallazgo C: sin MFA, NIST recomienda 15+ caracteres de contraseña en vez de 8) — no lo arreglé porque `auth.py` no es mi archivo. El resto (entropía de secretos, fijación de sesión, inyección SQL en los módulos nuevos) está bien.

---

## Regla de siempre

**No cambiar código de otro sin avisar.** Si encuentro algo en `perfil.py`, `registro.py` o `auth.py` (que no son mis archivos), lo anoto en `HALLAZGOS.md` y aviso, no lo arreglo yo directo.

---

## Resumen para Juan (pegar en el PR o avisar por el chat del equipo cuando se pueda pushear)

Mientras no se podía subir nada al repo (desde las 12:30), seguí trabajando en local, todo comentado y en commits separados por tarea, en estas ramas (ninguna pusheada todavía):

1. **`matias/busqueda-sin-acentos`** — arregla que buscar "cafe" no encontraba "Café" (y mayúsculas). Con test nuevo.
2. **`matias/research-2`** — agrega a `HALLAZGOS.md` el research de autenticación/sesiones/inyección. Un hallazgo de sugerencia sobre largo de contraseña (Hallazgo C), sin tocar `auth.py`.
3. **`matias/plantilla-faraday`** — agrega `tests/test_faraday.py`, el esqueleto para cuando lleguen los hallazgos de Faraday a las 17 hs.
4. **`matias/plan-2`** (esta rama) — este mismo plan, actualizado con los resultados de cada tarea.

Las 4 ramas parten de `main` en el mismo punto (`ee7355a`, después del merge de `feat/perfil`) y no se tocan entre sí, así que se pueden abrir 4 PRs chicos sin conflicto, o juntarlas en una sola rama antes de pushear si se prefiere un solo PR. `pytest -q` da todo verde en cada una. Cuando se pueda volver a pushear, avisame y las subo.
