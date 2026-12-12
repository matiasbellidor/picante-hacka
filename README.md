# picante-hacka

Tienda online (Flask) con 10 funciones de ecommerce, más un **portero**: un proxy
que detecta ataques y, en vez de dejarlos tocar la tienda real, los desvía a una
copia falsa con datos inventados donde queda todo grabado como prueba.

## Correr localmente

```bash
pip install -r requirements-dev.txt
flask --app tienda init-db
PAGO_SIMULADO=1 flask --app tienda run --debug
pytest -q
```

Abrir http://127.0.0.1:5000. La base se crea con 10 productos y el cupón `BIENVENIDA10`.
`PAGO_SIMULADO=1` prende la pasarela de prueba (sandbox); sin esa variable está apagada.

**Crear un admin** (la contraseña se pide por teclado): `flask --app tienda crear-admin admin@tienda.com`

**En producción:**

```bash
SECRET_KEY=algo-largo-y-al-azar PAGO_SECRETO=otro-secreto COOKIE_SEGURA=1 PROXIES=1 gunicorn "tienda:create_app()"
```

Nunca usar `--debug` en producción. Detalles de despliegue y variables: [DESPLIEGUE.md](DESPLIEGUE.md).

## Verificar un despliegue

```bash
python scripts/verificar_despliegue.py <url>
```

Solo hace pedidos GET (no crea cuentas ni pedidos). Revisa que la versión publicada
tenga los arreglos: página 404 real, headers de seguridad, cookie con HttpOnly/SameSite,
el webhook de pago sin firma rechazado y que `/.env` y `/.git/config` no se filtren.
Ver [DESPLIEGUE.md](DESPLIEGUE.md) para el detalle de cada chequeo.

## OWASP Top 10: cómo lo frenamos y cómo lo probamos

| Riesgo OWASP | Cómo lo frenamos | Prueba automática |
|---|---|---|
| A01 Control de acceso roto | Cada pedido/reseña se valida contra el dueño de la sesión; el campo `rol` del cliente se ignora; el admin requiere sesión de admin | `tests/test_seguridad.py::test_b_no_ve_ni_paga_el_pedido_de_a`, `::test_perfil_ignora_el_campo_rol`, `::test_cliente_no_entra_al_admin` |
| A02 Fallas criptográficas | Cookies firmadas y `HttpOnly`/`SameSite`, `COOKIE_SEGURA=1` fuerza HTTPS + HSTS en producción, claves nunca en los registros | `tests/test_seguridad.py::test_cookie_de_sesion_httponly_y_samesite`, `tests/test_auditoria.py::test_hsts_con_cookie_segura` |
| A03 Inyección (SQL/XSS) | Consultas parametrizadas y escape automático de plantillas; el portero además detecta SQLi/XSS claros (`union select`, `<script>`...) y los desvía a la copia | `tests/test_seguridad.py::test_sqli_en_busqueda_no_devuelve_filas_de_mas`, `::test_xss_en_resena_se_escapa`, `tests/test_portero.py::test_ataque_seguro_se_desvia` |
| A04 Diseño inseguro | Tope de unidades por pedido, pedidos vencidos se cancelan antes de cualquier pago, cupones de un solo uso | `tests/test_faraday.py::test_faraday_8_tope_de_unidades_tambien_en_el_checkout`, `tests/test_seguridad.py::test_cupon_no_se_puede_reutilizar` |
| A05 Configuración de seguridad incorrecta | Headers CSP/X-Frame-Options/X-Content-Type-Options/Permissions-Policy, errores genéricos sin traza, producción no arranca sin secretos | `tests/test_seguridad.py::test_headers_de_seguridad`, `::test_error_500_es_generico`, `tests/test_endurecer.py::test_produccion_no_arranca_sin_secretos` |
| A06 Componentes vulnerables | Informe de Faraday revisado y cerrado en código (no solo en la versión publicada) | [RESPUESTA_FARADAY.md](RESPUESTA_FARADAY.md), `pytest -q tests/test_faraday.py` |
| A07 Fallas de identificación y autenticación | Rate-limit en login/registro, contraseña mínima de 10 caracteres, sesión de admin vence a los 30 min, "cerrar todas mis sesiones" | `tests/test_seguridad.py::test_fuerza_bruta_en_login_da_429`, `tests/test_refuerzo.py::test_registro_rechaza_contrasenas_de_menos_de_10`, `::test_admin_vence_a_los_30_minutos_sin_actividad` |
| A08 Fallas de integridad de software/datos | Webhook de pago exige firma válida y no confía en el monto que manda el cliente; precio del carrito siempre sale de la base | `tests/test_seguridad.py::test_webhook_sin_firma_o_con_firma_mala_da_400`, `::test_precio_mandado_por_el_cliente_se_ignora` |
| A09 Fallas de registro y monitoreo | El portero anota cada visita (IP+navegador, ruta, decisión) y detecta enumeración de ids/404 en una ventana deslizante; panel en vivo | `tests/test_portero_enumeracion.py::test_enumerar_pedidos_en_activo_marca_y_lo_siguiente_va_a_la_copia`, `tests/test_portero_panel.py::test_resumen_cuenta_visitas_destinos_y_ataques` |
| A10 SSRF / server-side request forgery (y falsificación de proxy) | El portero no le cree a headers `X-Forwarded-*` del visitante salvo detrás de un proxy propio declarado, y no reenvía URLs absolutas ni redirige a hosts internos | `tests/test_portero_seguridad.py::test_url_absoluta_en_la_linea_no_sale_a_otro_host`, `::test_x_forwarded_for_falso_no_sirve_para_esquivar` |

Más pruebas: `tests/test_portero_seguridad.py` (fallas del propio portero como proxy),
`tests/test_portero_trucha.py` (canarios y datos falsos de la copia), `pytest -q`
corre todo.

## Documentación completa

- [portero/README.md](portero/README.md): cómo funciona el portero, reglas de desvío, demo y panel.
- [DESPLIEGUE.md](DESPLIEGUE.md): actualizar y verificar la tienda publicada.
- [RESPUESTA_FARADAY.md](RESPUESTA_FARADAY.md): respuesta al informe de pentest.
- [docs/](docs/): notas de planificación del equipo (plan de seguridad, guía de pruebas, triaje, pitch, guidelines, etc.).
