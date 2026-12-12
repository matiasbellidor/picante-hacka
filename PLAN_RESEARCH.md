# Plan de research (prioridad baja)

Para 2 personas. Cada bloque tiene un tiempo máximo.

**La tienda va primero.** Si alguna de las 10 funciones está atrasada, se corta el research.

Las respuestas se anotan al final de este archivo.

---

## Persona 1: reglas y pago (45 min)

**1. Preguntarle a un mentor (10 min)**

- ¿Cuál es la pasarela de pago definida? ¿Hay claves de prueba?
- ¿Dónde hay que publicar la tienda? ¿Hay que avisar la dirección?
- ¿El ataque empieza a las 14 o a las 15 hs?
- ¿Cómo se puntúan los hallazgos? ¿Uno crítico resta más?
- ¿Se pueden poner trampas (rutas o usuarios señuelo) o frenar al escáner? ¿O cuentan como hallazgo?
- ¿Se puede usar la protección del hosting o un WAF?

**2. Leer la documentación de la pasarela (25 min)**

- ¿Cómo le avisa al servidor que un pago se confirmó?
- ¿Cómo se verifica que ese aviso es auténtico?
- ¿Qué tarjetas o datos de prueba hay?

**3. Entregable (10 min)**

Cinco líneas: "así se confirma un pago de forma segura en nuestra tienda".

---

## Persona 2: el ataque y la demo (45 min)

**1. Averiguar cómo trabaja Faraday (15 min)**

- ¿Qué herramientas usan para atacar?
- ¿Qué formato tiene el reporte que devuelven? ¿Trae gravedad y pasos para repetir el ataque?

Se puede preguntar a un mentor o mirar la web de Faraday.

**2. Preparar las cuentas de prueba (10 min)**

- Usuario A, usuario B y un admin.
- Cada uno con un dato único y fácil de reconocer, por ejemplo la dirección "Calle A 111" y "Calle B 222". Si el dato de B aparece en la pantalla de A, hay una fuga.

**3. Preparar el plan B de la demo (20 min)**

- Cómo grabar la pantalla.
- Cómo correr la tienda en la compu sin internet.
- Leer el guion de 3 minutos en [REAPER_IMMUNE.md](REAPER_IMMUNE.md), sección 8.

---

## Si sobra tiempo (cualquiera de los dos)

Recorrer a mano la lista de auto-ataque de [REAPER_IMMUNE.md](REAPER_IMMUNE.md), sección 4, sobre las funciones que ya estén hechas. Anotar qué falla.

---

## Respuestas

**Persona 1**

- Pasarela:
- Dónde se publica:
- Hora del ataque:
- Puntaje de hallazgos:
- Trampas y WAF:
- Cómo se confirma un pago:

**Persona 2**

- Herramientas de Faraday:
- Formato del reporte:
- Cuentas de prueba:
- Plan B de la demo:
