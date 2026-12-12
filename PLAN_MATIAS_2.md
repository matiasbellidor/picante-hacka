# Plan de Matías (2ª ronda): preparar el ataque de Faraday y seguir auditando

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
| 2 | Catálogo y búsqueda | Ver los 10 productos con su imagen propia, buscar "mate", filtrar por precio mínimo/máximo, ordenar | |
| 3 | Detalle | Precio, stock e imagen de cada producto | |
| 9 | Reseñas | Publicar una reseña, verla desde otra cuenta, borrar solo la propia | |

Anotar el resultado en un issue de GitHub (no hace falta PR): https://github.com/matiasbellidor/picante-hacka/issues/new

---

## Tarea 2: repasar HALLAZGOS.md contra la base actual (20 min)

Los hallazgos A y B de la ronda anterior (id gigante → 500, cookie de sesión viva tras logout) ya los arregló Juan en `95ceaf8`. Confirmar que siguen arreglados contra el código de `main` actual:

```bash
git checkout main && git pull
pytest -q tests/test_auditoria.py -k "ids_gigantes or logout_anula"
```

Si algo volvió a romperse, abrir rama `matias/hallazgo-x-regresion`, escribir la prueba que lo prueba y avisar al equipo antes de tocar el código de otro.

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

---

## Tarea 4: seguir el research de temas nuevos (30 min, si sobra tiempo)

Usar las guías de `security-skills/` que todavía no se revisaron a fondo:

| Tema | Guía | Qué mirar en nuestro código |
|---|---|---|
| Autenticación | `security-skills/CheatSheetSeries/cheatsheets/Authentication_Cheat_Sheet.md` | `tienda/auth.py`: política de contraseñas, mensajes de error, límite de intentos |
| Inyección NoSQL/SQL avanzada | `security-skills/PayloadsAllTheThings/SQL Injection/` | Confirmar que ningún `execute(f"..."` se coló en los módulos nuevos (`perfil.py`, `registro.py`) |
| Prompt injection / agentes | `security-skills/CheatSheetSeries/cheatsheets/` (buscar "AI" o "LLM" si existe) | No aplica directo a esta tienda (no usa IA), anotar igual por si se agrega algo con IA después |

Anotar cualquier hallazgo nuevo en `HALLAZGOS.md`, agregando una fila a la tabla existente (no reescribir lo que ya hay).

---

## Regla de siempre

**No cambiar código de otro sin avisar.** Si encuentro algo en `perfil.py` o `registro.py` (que no son mis archivos), lo anoto en `HALLAZGOS.md` y aviso, no lo arreglo yo directo.
