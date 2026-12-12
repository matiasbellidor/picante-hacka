# Plan de Matías: buscar fallas antes que Faraday

**Objetivo:** encontrar fallas en nuestra tienda antes de las 14 hs, con temas que todavía nadie investigó.

**Cómo trabajar:**
- Cada tarea tiene un tiempo máximo. Si te trabás más de 10 minutos, pasá a la siguiente y avisá.
- **No cambies el código de la tienda.** Solo anotá lo que encuentres en `HALLAZGOS.md`, al final de este plan. Los arreglos los hace Juan.
- **Atacá solo nuestra tienda en tu compu** (`http://127.0.0.1:5000`). Nunca la de otro equipo ni una web real.

---

## Paso 0: preparar todo (10 min)

```bash
git pull
git submodule update --init --depth 1   # baja las guías de security-skills
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pytest
pytest -q
flask --app tienda run --debug
```

- `pytest -q` tiene que decir "41 passed". Si no, avisá antes de seguir.
- Creá dos cuentas: **A** con dirección "Calle A 111" y **B** con dirección "Calle B 222". Si alguna vez ves "Calle B 222" estando logueado como A, encontraste una falla.

---

## Tarea 1: auto-ataque a mano (40 min)

Abrí [GUIA_PRUEBAS.md](GUIA_PRUEBAS.md), sección 2, y probá cada fila en el navegador.

Para cada prueba anotá: **qué probaste, qué pasó y si es falla o no.**

Ayudas:
- Para mandar valores raros (cantidad negativa, otro id), abrí las herramientas del navegador (F12), pestaña "Elementos", y cambiá el valor del formulario antes de enviarlo.
- Para ver los pedidos de otro usuario, cambiá el número en la dirección: `/pedidos/1`, `/pedidos/2`...

---

## Tarea 2: temas que nadie investigó todavía (60 min, 15 min cada uno)

Usá las guías que ya subiste en `security-skills/CheatSheetSeries/cheatsheets/`. Para cada tema: leé la guía, compará con nuestra tienda y anotá qué nos falta.

| Tema | Guía para leer | Qué probar en la tienda |
|---|---|---|
| **Dos pedidos al mismo tiempo** (race condition) | `Business_Logic_Security_Cheat_Sheet.md` | Abrí 2 pestañas con el mismo carrito y el cupón `BIENVENIDA10`. Apretá "Finalizar compra" en las dos casi a la vez. ¿Se usó el cupón dos veces? ¿Se vendió más que el stock? |
| **Sesiones** | `Session_Management_Cheat_Sheet.md` | Hacé login, copiá la cookie `session` (F12 → Aplicación → Cookies), salí, y pegala de nuevo. ¿Volvés a entrar? Anotalo, es un tema conocido de Flask. |
| **Subida de archivos** | `File_Upload_Cheat_Sheet.md` | Solo si tenés el admin: subí un `.svg`, un `.html` renombrado a `.png` y un archivo de 5 MB. Todos se tienen que rechazar. |
| **Mensajes de error** | `Error_Handling_Cheat_Sheet.md` | Probá rutas raras: `/productos/99999999999999999999`, `/pedidos/abc`, `/?min=-1&orden=;DROP`. ¿Alguna muestra detalles técnicos o da error 500? |

---

## Tarea 3: escáner automático, como hace un atacante (30 min, opcional)

Solo si tenés Docker. Corre un escáner contra **nuestra** tienda en tu compu:

```bash
docker run --rm --network host ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t http://127.0.0.1:5000
```

Copiá a `HALLAZGOS.md` las líneas que dicen **WARN** o **FAIL**. No hace falta entenderlas todas: las revisa Juan.

---

## Cuando termines: parte del trabajo de Juan

1. **Pruebas que faltan.** En `tests/test_seguridad.py` hay 2 pruebas marcadas con `skip`, porque cuando se escribieron esas funciones no existían. Ahora sí existen:
   - **B no puede borrar la reseña de A.** Pista: la ruta es `POST /resenas/borrar/<id>` y tiene que responder 404.
   - **Un cliente no puede entrar al admin ni subir imágenes.**

   Copiá el estilo de las otras pruebas del archivo y corré `pytest -q`.
2. **Por cada falla que encuentres, una prueba nueva** que hoy falle. Cuando Juan la arregle, va a pasar. Eso es justo lo que se muestra en la demo.

---

## HALLAZGOS.md: cómo anotar

Creá el archivo `HALLAZGOS.md` y anotá cada cosa en una fila:

| # | Qué probé | Qué pasó | ¿Falla? | Gravedad (alta, media o baja) |
|---|---|---|---|---|
| 1 | Cupón en 2 pestañas a la vez | Se aplicó una sola vez | No | — |

Subilo cada vez que termines una tarea:

```bash
git add HALLAZGOS.md
git commit -m "Hallazgos tarea N"
git pull
git submodule update --init --depth 1   # baja las guías de security-skills
git push
```
