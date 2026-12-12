# Respuesta al informe de Faraday

Faraday encontró 16 cosas. Para cada una hay una prueba automática en
`tests/test_faraday.py` que repite el ataque contra el código nuevo.

Para correrlas: `pytest -q tests/test_faraday.py`

| # | Hallazgo | Gravedad | Estado en la versión nueva | Prueba que lo demuestra |
|---|----------|----------|----------------------------|-------------------------|
| 1 | La cookie del admin sigue sirviendo después de salir (reactivar productos) | Crítica | Cerrado antes | `test_faraday_1_cookie_admin_vieja_no_reactiva_productos` |
| 2 | Llevarse todo el stock de un producto sin pagar y quedárselo para siempre | Alta | Cerrado ahora | `test_faraday_2_acaparar_todo_el_stock_no_dura_mas_de_15_minutos` |
| 3 | Llevarse todo el stock de varios productos en un solo pedido | Alta | Cerrado ahora | `test_faraday_3_un_pedido_no_se_lleva_el_stock_de_varios_productos` |
| 4 | Las cookies (cliente y admin) siguen sirviendo después de salir | Alta | Cerrado antes | `test_faraday_4_cookies_de_cliente_y_admin_mueren_con_el_logout` |
| 5 | El pago de prueba está prendido: se paga gratis | Alta | Cerrado antes | `test_faraday_5_pago_simulado_apagado_da_404` |
| 6 | La cookie vieja del admin abre "editar producto" | Alta | Cerrado antes | `test_faraday_6_cookie_admin_vieja_no_abre_ni_guarda_editar` |
| 7 | Igual que el 2 (repetido), por el aviso de la pasarela | Alta | Cerrado ahora | `test_faraday_7_pedido_vencido_no_se_paga_por_el_webhook` |
| 8 | Igual que el 3 (repetido) | Alta | Cerrado ahora | `test_faraday_8_tope_de_unidades_tambien_en_el_checkout` |
| 9 | Igual que el 5 (repetido) | Alta | Cerrado antes | `test_faraday_9_pago_simulado_viene_apagado_por_defecto` |
| 10 | No se probó subir un SVG (puede traer código) | Media | Cerrado ahora | `test_faraday_10_svg_con_script_rechazado` |
| 11 | Se puede pagar un pedido vencido (16 minutos después) | Media | Cerrado ahora | `test_faraday_11_pagar_simulado_rechaza_pedido_vencido` |
| 12 | La sesión no se borra en el servidor al salir | Media | Cerrado antes | `test_faraday_12_cookie_de_cliente_vieja_no_ve_sus_datos` |
| 13 | La clave del admin podría usarse en otros servicios | Baja | No es del código: es un consejo (no repetir la clave del admin en ningún otro lado) | No tiene prueba |
| 14 | Un número de producto gigante rompe la página (error 500) | Baja | Cerrado antes | `test_faraday_14_id_gigante_da_404` |
| 15 | La foto se revisa solo por el principio del archivo | Info | Cerrado ahora | `test_faraday_15_se_revisa_el_archivo_entero_no_solo_el_principio` |
| 16 | Aceptó una foto JPEG con `<script>` pegado | Info | Cerrado ahora | `test_faraday_16_jpeg_con_script_pegado_rechazado` |

## Qué cambiamos ahora

- **Pedidos vencidos (2, 3, 7, 8, 11):** antes, un pedido sin pagar vencía a los 15 minutos
  solo si alguien abría ciertas páginas. Ahora, antes de confirmar cualquier pago (pago de
  prueba o aviso de la pasarela), la tienda cancela los pedidos vencidos y devuelve el stock.
  Un pedido de más de 15 minutos ya no se puede pagar.
- **Tope por pedido (3, 8):** un carrito o pedido puede tener hasta 20 unidades en total
  (sumando todos los productos). Así nadie se lleva el stock de varios productos de una vez.
- **Fotos del admin (10, 15, 16):** ahora se revisa el archivo entero: el principio y el
  final (JPEG termina en FF D9, PNG en IEND, WEBP mide lo que dice), y se rechaza si tiene
  adentro `<script`, `<svg`, `<?xml`, `<html` y parecidos. SVG nunca se acepta.

La mayoría ya estaba arreglada en el código; la versión online era vieja.
