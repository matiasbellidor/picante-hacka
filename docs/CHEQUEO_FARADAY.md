# Chequeo de las pruebas de Faraday

Verificación de que cada uno de los 16 hallazgos de `RESPUESTA_FARADAY.md` tiene su
prueba en `tests/test_faraday.py` y que esa prueba pasa. Cada prueba se corrió
individualmente con:

```
.venv/Scripts/python.exe -m pytest tests/test_faraday.py::<nombre_de_la_prueba> -q
```

| # | Hallazgo (resumen corto) | Prueba | ¿Pasa? |
|---|--------------------------|--------|--------|
| 1 | Cookie vieja del admin reactiva productos | `test_faraday_1_cookie_admin_vieja_no_reactiva_productos` | sí |
| 2 | Acaparar todo el stock de un producto sin pagar | `test_faraday_2_acaparar_todo_el_stock_no_dura_mas_de_15_minutos` | sí |
| 3 | Un pedido se lleva el stock de varios productos | `test_faraday_3_un_pedido_no_se_lleva_el_stock_de_varios_productos` | sí |
| 4 | Cookies de cliente y admin siguen sirviendo tras salir | `test_faraday_4_cookies_de_cliente_y_admin_mueren_con_el_logout` | sí |
| 5 | Pago simulado prendido en producción | `test_faraday_5_pago_simulado_apagado_da_404` | sí |
| 6 | Cookie vieja del admin abre "editar producto" | `test_faraday_6_cookie_admin_vieja_no_abre_ni_guarda_editar` | sí |
| 7 | Igual al #2, por el webhook de la pasarela | `test_faraday_7_pedido_vencido_no_se_paga_por_el_webhook` | sí |
| 8 | Igual al #3, en el checkout | `test_faraday_8_tope_de_unidades_tambien_en_el_checkout` | sí |
| 9 | Igual al #5, por defecto sin configurar nada | `test_faraday_9_pago_simulado_viene_apagado_por_defecto` | sí |
| 10 | Subida de SVG con script no se probó | `test_faraday_10_svg_con_script_rechazado` | sí |
| 11 | Se puede pagar un pedido ya vencido | `test_faraday_11_pagar_simulado_rechaza_pedido_vencido` | sí |
| 12 | La sesión no se borra en el servidor al salir | `test_faraday_12_cookie_de_cliente_vieja_no_ve_sus_datos` | sí |
| 13 | Reusar la clave del admin en otros servicios | no tiene prueba | no aplica (no es un bug de código) |
| 14 | Id de producto gigante rompe la página (500) | `test_faraday_14_id_gigante_da_404` | sí |
| 15 | La foto se revisa solo por el principio del archivo | `test_faraday_15_se_revisa_el_archivo_entero_no_solo_el_principio` | sí |
| 16 | Acepta un JPEG con `<script>` pegado | `test_faraday_16_jpeg_con_script_pegado_rechazado` | sí |

## Resultado

Se corrieron las 15 pruebas (hallazgo #13 no tiene prueba porque no es un bug de
código, es un consejo de buena práctica). Las 15 pasan. También corre bien toda la
suite junta: `pytest -q tests/test_faraday.py` → `15 passed`.
