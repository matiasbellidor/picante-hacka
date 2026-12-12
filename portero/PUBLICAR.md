# Poner el portero en la tienda online

Hoy el túnel de Cloudflare apunta a `127.0.0.1:8000`, donde atiende la tienda vieja
(gunicorn directo). Con estos scripts el **link público no cambia**: en `:8000` pasa a
atender el portero, que manda a los clientes a la tienda real y a los atacantes a la copia.

```
Antes:  túnel -> :8000 tienda vieja (base ~/tienda-online/tienda.db)

Después: túnel -> :8000 PORTERO -+- normal   -> :9101 tienda REAL nueva (MISMA base y secretos)
                                 +- atacante -> :9102 tienda COPIA (datos falsos, base aparte)
```

| Script | Qué hace |
|---|---|
| `portero/publicar.sh` | Levanta real, copia y portero de ensayo (:9100), los comprueba, **pregunta** y recién ahí cambia `:8000` |
| `portero/volver_atras.sh` | Vuelve a la tienda vieja directa en `:8000` (no pregunta, tarda menos de 1 s) |
| `portero/marcas.sh` | Ver, marcar o desmarcar IPs, y reiniciar el portero (por ejemplo, para cambiar la lista blanca) |

## Checklist para el dueño (5 pasos)

1. **Dejar abierta** la terminal donde corre `publicar_tienda.sh` (ahí vive el túnel; si se
   cierra, el link muere). Abrir **otra** terminal para lo que sigue.
2. Ir al repo con el código nuevo y correr: `bash portero/publicar.sh`
   (si los scripts todavía no están en `main`: `RAMA=juan/portero-online bash portero/publicar.sh`).
   Si conocés las IPs de los jueces, agregá adelante `PORTERO_LISTA_BLANCA="1.2.3.4,5.6.7.8"`.
3. Mirar que todos los `[OK]` del paso 5 estén bien. Escribir `si` cuando pregunte.
   Si escribís otra cosa, no se toca `:8000` (real, copia y portero de ensayo quedan andando;
   volvé a correr el script cuando quieras y va directo a la pregunta).
4. Entrar al link público desde el celular: tiene que verse la tienda e iniciar sesión
   (las sesiones abiertas se cortan una vez, hay que volver a entrar).
5. Dejar mirando el panel (el comando aparece al final) y, si algo anda mal,
   correr **`bash portero/volver_atras.sh`**.

## Cuánto dura el corte

El script para el gunicorn viejo y en ese mismo momento arranca el portero en `:8000`.
En el ensayo el corte fue de **unos 0,2 segundos** (180 ms medidos; un sondeo cada 50 ms vio
1 sola falla en 400 pedidos). Volver atrás tardó 0,3 s. Contá con **1 a 3 segundos** como
máximo: lo que llegue en ese momento recibe un error de Cloudflare y basta con recargar.

Si el portero no responde en 15 s, el script **vuelve solo** a la tienda vieja.

¿Por qué no apuntar el túnel a `:9100`? Porque habría que reiniciar `cloudflared` y un túnel
rápido (`trycloudflare.com`) **cambia de link** cada vez que arranca. Por eso el portero
toma el puerto `:8000`.

## Decisión: `PAGO_SIMULADO=1`

Se deja **prendido** (1), igual que hoy. Motivo: la función 6 del enunciado exige
"checkout con pago en sandbox" y la única pasarela que tenemos es la simulada. Con 0 el botón
de pago da 404 y esa función no pasa (−5 puntos).

Ojo: en el código nuevo el valor por defecto cambió a 0; por eso los scripts lo pasan
explícito. Con la simulada cualquier cliente puede marcar **su propio** pedido como pagado
sin pagar: es un sandbox, no hay plata real, y el pedido solo pasa a "pagada" con el aviso
firmado del servidor (monto exacto, solo pedidos pendientes). Cuando haya una pasarela real,
correr con `PAGO_SIMULADO=0`.

## Riesgos

- **Falsos positivos con los jueces.** El portero solo desvía lo seguro (rutas trampa como
  `/.env`, inyección SQL clara, `<script>`, `../`, herramientas como sqlmap o nikto). Un recorrido
  normal no se desvía (está probado en `tests/test_portero.py`). Pero si el **escáner** de los
  jueces sale de la misma IP que el mentor que recorre las funciones, después del escaneo el
  mentor queda en la copia (datos falsos, su cuenta no existe ahí) y las funciones "fallan".
  Qué hacer: poner sus IPs en `PORTERO_LISTA_BLANCA` si las sabemos, o apenas pase,
  `bash portero/marcas.sh desmarcar <IP>` (se ve la IP en el panel o con `marcas.sh lista`).
  También el escáner, al quedar en la copia, escanea la copia (mismo código, otros datos).
- **Sesiones que se cortan.** La versión nueva anula las cookies viejas al cerrar sesión
  (`ver_sesion`); las sesiones abiertas con la versión vieja no tienen ese dato y se cortan
  **una vez** en el cambio. El carrito está en la base y no se pierde; el cupón aplicado sí
  (hay que volver a ponerlo). Al volver atrás las sesiones nuevas siguen valiendo.
- **Atacantes ya marcados.** Hoy no hay ninguno: la tienda vieja no tiene portero. El portero
  arranca con la lista vacía y marca a cada atacante en su primer ataque seguro; desde ahí
  todo lo que hace va a la copia y pierde su sesión de la real (a propósito). Las marcas se
  guardan en `~/tienda-portero/marcadas.db` y **sobreviven** a reinicios, a volver atrás y a
  publicar de nuevo. Si ya sabemos IPs de atacantes (en `~/tienda-online/registro.jsonl`,
  campo `xff`), se pueden marcar antes: `bash portero/marcas.sh marcar <IP> <IP>...`.
  Cuidado: si marcamos una IP compartida (una facultad, un wifi), todos los de ahí van a la copia.
- **La base es la misma.** Durante el ensayo (antes de decir `si`) la vieja y la nueva usan la
  misma base a la vez; SQLite lo aguanta y la nueva casi no recibe pedidos. Al arrancar, la
  nueva agrega la columna `ver_sesion`; la versión vieja la ignora (probado: vuelve atrás y
  los usuarios siguen entrando). Antes de todo se guarda un respaldo en
  `~/tienda-portero/respaldos/`.
- **Otros cambios que trae la versión nueva:** ahora ve la IP real de cada visitante
  (antes todos eran `127.0.0.1` y el límite de intentos era uno solo para todos); los pedidos
  pendientes de más de 15 minutos se cancelan y devuelven el stock.
- Si la copia se cae, el atacante recibe un error genérico; nunca se lo manda a la real.

## Cómo comprobar que funciona

Todo local, sin tocar el link público:

```bash
# El portero es el que escucha en :8000
ss -ltnp 'sport = :8000'                     # tiene que decir el PID de pids/portero-publico.pid
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/          # 200

# Un "ataque" de prueba con una IP inventada (de documentación, nadie la usa):
curl -s -o /dev/null -w '%{http_code}\n' -H 'X-Forwarded-For: 203.0.113.9' http://127.0.0.1:8000/.env
tail -1 ~/tienda-portero/decisiones.jsonl    # "ip": "203.0.113.9" ... "destino": "copia"
bash portero/marcas.sh desmarcar 203.0.113.9 # limpiar la prueba

# Panel en vivo (visitas, real/copia, IPs marcadas, últimas decisiones)
cd ~/tienda-portero/app && PORTERO_DECISIONES=~/tienda-portero/decisiones.jsonl \
  PORTERO_MEMORIA=~/tienda-portero/marcadas.db <python> -m portero.estado --seguir
```

Además: en `~/tienda-online/registro.jsonl` ahora aparecen las IPs reales de los clientes
(antes todas eran `127.0.0.1`), y lo que hacen los atacantes queda en `~/tienda-portero/copia.jsonl`.

No probar ataques desde tu propia conexión contra el link: tu IP queda marcada y pasás a la copia
(se arregla con `marcas.sh desmarcar <tu IP>`).

## Dónde queda cada cosa

| Ruta | Qué es |
|---|---|
| `~/tienda-online/tienda.db`, `secretos.env` | Producción: se usan tal cual (no se copian ni se cambian) |
| `~/tienda-online/registro.jsonl` | Registro de la tienda real (el mismo de siempre) |
| `~/tienda-portero/app/` | Código nuevo (tienda real y portero) |
| `~/tienda-portero/copia/`, `copia.db`, `copia.jsonl` | La copia: código aparte, base con datos falsos, lo que hicieron los atacantes |
| `~/tienda-portero/decisiones.jsonl`, `marcadas.db` | Decisiones del portero e IPs marcadas |
| `~/tienda-portero/logs/`, `pids/` | Logs y PIDs de cada proceso |
| `~/tienda-portero/viejo.txt` | Cómo estaba corriendo la tienda vieja al momento del cambio |

Los procesos nuevos quedan sueltos de la terminal (se puede cerrar la terminal de
`publicar.sh`); el túnel no, ese sigue en la terminal de `publicar_tienda.sh`.

## Variables (para ensayar o cambiar algo)

| Variable | Por defecto |
|---|---|
| `REPO`, `RAMA` | `~/picante-hacka`, `main` |
| `DIR_PROD` | `~/tienda-online` (base, secretos, registro y código viejo) |
| `DIR_NUEVO` | `~/tienda-portero` |
| `PY` | el python del venv que usa producción hoy |
| `PUERTO_PUBLICO`, `PUERTO_PORTERO`, `PUERTO_REAL`, `PUERTO_COPIA` | `8000`, `9100`, `9101`, `9102` |
| `PAGO_SIMULADO` | `1` |
| `PORTERO_LISTA_BLANCA` | vacía (se recuerda la última usada) |

## Cómo ensayarlo (sin tocar producción)

Copiar la base y los secretos a una carpeta de prueba, levantar ahí una "tienda vieja" en otro
puerto, y correr los scripts con otros puertos:

```bash
P=/tmp/ensayo; mkdir -p $P && chmod 700 $P
python3 -c "import sqlite3; d=sqlite3.connect('$P/tienda.db'); sqlite3.connect('file:$HOME/tienda-online/tienda.db?mode=ro', uri=True).backup(d)"
cp ~/tienda-online/secretos.env ~/tienda-online/gunicorn.conf.py $P/ && cp -a ~/tienda-online/tienda $P/
export DIR_PROD=$P DIR_NUEVO=$P/nuevo PUERTO_PUBLICO=28000 PUERTO_PORTERO=28100 PUERTO_REAL=28101 PUERTO_COPIA=28102
(cd $P && source secretos.env && DATABASE=$P/tienda.db PROXIES=1 PAGO_SIMULADO=1 \
  <python> -m gunicorn --bind 127.0.0.1:28000 "tienda:create_app()" &)   # la "vieja" de prueba
bash portero/publicar.sh          # escribir si
bash portero/volver_atras.sh      # y al final apagar la "vieja" de prueba por su PID
```

Ensayado así: un usuario que ya estaba en la base entra por el portero, el admin de
producción entra y ve el panel, un `/.env` desde otra IP va a la copia (y ahí la cuenta del
usuario no existe), la IP queda marcada después de reiniciar, y al volver atrás la tienda vieja
acepta tanto a los usuarios viejos como a los creados con la nueva.
