# Plan: el portero (proxy). Solo local, no se sube hasta que Juan diga

**Idea:** un portero adelante de la tienda. Los clientes normales pasan a la tienda real. Los atacantes seguros van a una tienda copia con datos falsos, donde grabamos todo y lo convertimos en pruebas.

```
Visitante → PORTERO :9000 ─┬─ normal   → tienda REAL  :9001 (base real)
                           └─ atacante → tienda COPIA :9002 (base con datos falsos)
                                              ↓
                                  graba el ataque (copia.jsonl)
                                              ↓
                       genera pruebas → se corren contra la REAL
```

## Reglas del portero (para no perder puntos)

1. **Solo desvía cuando está seguro:** trampas (`/.env`, `/.git/config`...), inyección SQL, `<script>`, `../`, escáneres conocidos (sqlmap, nikto, nuclei...).
2. **Nunca desvía por cosas dudosas** (por ejemplo, entrar a `/pedidos/5`). Ante la duda, a la real.
3. **Una vez marcado, queda marcado:** esa IP va siempre a la copia, así el atacante no nota el cambio.
4. **Si la copia se cae, nunca manda a nadie a la real "por las dudas":** responde un error genérico.
5. **Lista blanca:** las IPs que pongamos (jueces, nosotros) nunca se desvían.

## Pasos

| # | Qué | Archivo |
|---|---|---|
| 1 | Portero: recibe, decide y reenvía | `portero/portero.py` |
| 2 | Decisión: reutiliza las reglas que ya tenemos | `tienda/reglas_vigia.py` |
| 3 | Copia con datos falsos (otros usuarios, emails y pedidos inventados) | `portero/datos_falsos.py` |
| 4 | Grabar lo que hace el atacante en la copia | `portero/copia.jsonl` |
| 5 | Convertir ataques grabados en pruebas contra la real | `portero/generar_pruebas.py` → `tests/test_desde_ataques.py` |
| 6 | Un comando para levantar todo | `portero/levantar.sh` |
| 7 | Pruebas del portero: falsos positivos (un cliente normal nunca se desvía) y desvío correcto | `tests/test_portero.py` |
| 8 | Demo: atacante → copia, cliente → real, prueba generada | `portero/README.md` |

## Cómo se prueba (en tu compu)

```bash
bash portero/levantar.sh      # levanta portero + real + copia
# cliente normal:  http://127.0.0.1:9000  → tienda real
# ataque:          http://127.0.0.1:9000/.env → desviado a la copia
python portero/generar_pruebas.py && pytest -q
```

## Qué NO hacemos hoy
- No lo ponemos adelante de la tienda online sin que Juan lo decida: si se equivoca con un juez, perdemos puntos.
- No usamos IA para decidir: son reglas fijas, rápidas y explicables.
