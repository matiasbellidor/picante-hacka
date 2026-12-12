"""Una prueba por cada hallazgo que entregue Faraday (ver TRIAJE.md).

Cómo usar este archivo:
1. Por cada hallazgo de Faraday, copiar la plantilla de abajo y completarla.
2. Nombrar la prueba `test_faraday_<numero>_<algo_corto>` (ej.: test_faraday_1_login_con_sqli_no_entra).
3. Correr SOLO esa prueba primero y ver que FALLA (rojo) contra el código viejo:
       pytest -q tests/test_faraday.py -k faraday_1
4. Arreglar el código (en el archivo que corresponda, avisando si no es el propio).
5. Correr la prueba de nuevo: tiene que pasar (verde).
6. Correr toda la suite antes de pushear: pytest -q

Las ayudas (`login`, `post`, `agregar`, `checkout`, `consultar`, `logueado`, clientes
`cliente_a`, `cliente_b`, `admin`, `anon`) están en `tests/conftest.py` — no reinventar
nada de ahí, importar de `conftest` como en `tests/test_seguridad.py`.
"""

from conftest import (
    CLAVE,
    DIRECCION_A,
    DIRECCION_B,
    agregar,
    aplicar_cupon,
    checkout,
    comprar,
    consultar,
    crear_admin,
    login,
    logueado,
    pagar_simulado,
    post,
    productos_con_stock,
    registrar,
    token,
)

# --- Plantilla (copiar y completar por cada hallazgo de Faraday) -------------------
#
# def test_faraday_N_nombre_corto(app, anon, cliente_a, cliente_b, admin):
#     """
#     Hallazgo #N de Faraday: <nombre del hallazgo>.
#     Gravedad: <Critical/High/Medium/Low/Info>.
#     Ruta y payload: <POST /ruta, campo=valor>.
#     Qué lograba el ataque: <en una frase>.
#     """
#     # 1. Reproducir el ataque exactamente como lo hizo Faraday.
#     respuesta = ...
#
#     # 2. Afirmar que el ataque NO logra lo que logró en el reporte.
#     assert ...
#
#     # 3. Si corresponde, afirmar que la operación normal sigue funcionando
#     #    (que el arreglo no rompió nada para un usuario real).
#     assert ...
