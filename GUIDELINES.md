# Guías de UX, legal, conversión y diseño

Reglas prácticas para aplicar durante el desarrollo del ecommerce. Si una regla choca con un requisito concreto del proyecto, discutirlo en equipo antes de desviarse.

## 1. Legal y compliance
- Escanear el código por claves o contraseñas expuestas; sacarlas del repo o moverlas a variables de entorno.
- Incluir consentimiento informado en formularios que lo requieran.
- Dar al usuario una forma de eliminar sus datos.
- Verificar licencias de fotos y tipografías antes de usarlas.
- Agregar banner de cookies si se usa analytics o pixels de terceros.
- Agregar Términos y Condiciones si corresponde.

## 2. Patrones de UX/UI obligatorios
- **FAQs:** acordeón (secciones que expanden/colapsan).
- **Formularios largos o datos de compra:** stepper (barra de progreso por pasos), no preguntas sueltas sin contexto.
- **Barras de carga:** mostrar porcentaje (aunque sea simulado) para reducir ansiedad.
- **Cargas iniciales** (no procesos que el usuario espera activamente): skeleton screen, no barra de progreso.
- **Patrón de lectura:** el usuario lee las primeras 2-3 palabras a la izquierda antes de bajar; captar interés desde el inicio.
- **Tabs/segmentos:** mismo ancho en todas las opciones, aunque el texto sea corto.
- **Lista vs. grilla (tiendas):** selector de opción (como light/dark), no un toggle on/off.
- **Formularios:** sin asteriscos rojos; marcar los campos no obligatorios como "(opcional)".
- **Botones:** color según función (rojo = eliminar, verde = guardar).
- **Inputs:** permitir escribir y seleccionar.
- **Guía de formato:** mostrar el formato esperado (ej. fecha DD/MM/AA).
- **Códigos numéricos de 4 dígitos:** 4 casillas individuales, no un solo campo.
- **Lenguaje:** evitar minimalismo extremo ("Capítulo 1" en vez de "#1"); etiquetas de navegación cortas y precisas ("Inicio", no "Tu página principal").
- **Lenguaje humano:** "🛒 Agregar al carrito", no solo "Carrito" como acción.
- **Errores de input:** resaltar el campo en rojo y explicar el error junto al campo (no al final de la página).
- **Objetivo general:** que el usuario sienta comodidad, con mínimo estrés.

## 3. Tiempos de carga
- < 1 s → no mostrar nada.
- 1-6 s → skeleton screen.
- > 7 s (o si se espera que pase de 6 s) → barra de progreso o indicador de tiempo restante.
- Taps/interacciones del usuario: actualizar la UI primero (optimista) y sincronizar después.

## 4. Branding e intro
- Mostrar el logo con un efecto de motion-graphics acorde a la identidad al entrar al sitio.
- Respetar `prefers-reduced-motion` y que la intro no bloquee el contenido (cuenta para la regla de < 1 s).

## 5. Checklist antes de publicar (diseño visual)
- Escala de espaciado única (base 4px u 8px: 4, 8, 12, 16, 24, 32, 48, 64, 96). Nada de márgenes "a ojo".
- Más espacio ENTRE secciones que DENTRO de una sección.
- Máximo 3 niveles de jerarquía visual por pantalla; un solo focal point por sección.
- Máximo 2 familias tipográficas (una para títulos, otra para texto); escala tipográfica fija.
- Paleta 60-30-10 (60% neutro, 30% color secundario, 10% acento de acción). Un solo color para "acción".
- Agrupar por cercanía (Gestalt): en ficha de producto, título + precio + selector + botón juntos.
- Radios de borde limitados a 2-3 valores; transiciones de 150-250ms.
- Definir estados: hover, focus, active, disabled, loading, vacío, error.
- Proporción fija para imágenes de producto; mismo fondo/luz/encuadre en toda la fotografía de producto.
- El carrito se llama "Carrito" y el botón "🛒 Agregar al carrito" — no renombrar con eufemismos.
- Una sola acción dominante por pantalla; evitar dos botones igual de llamativos en la misma pantalla.

## 6. Conversión y checkout (ecommerce)
- Reducir el "costo de decidir": mostrar el total desde el inicio, permitir compra como invitado si aplica, no pedir datos que no se van a usar.
- Reseñas cerca del CTA de compra, no en una pestaña escondida.
- Garantías (envío, devolución, pago seguro) visibles junto al CTA y en el checkout.
- Escasez y urgencia **solo si son reales** (stock real, fecha de cierre real de cupón/promo). Nunca contadores falsos, stock inventado o reseñas fabricadas.
- Cupón de descuento: comunicar la pérdida de no usarlo a tiempo ("tu cupón expira en 24h") si el dato es real.
- Precios con 3 opciones (básica, recomendada, premium) cuando aplique, para anclar valor.

## Regla anti-tryhard (obligatoria)
Nunca aplicar una táctica de persuasión o UX que implique mentir: stock falso, cuentas atrás falsas, reseñas inventadas o descuentos inflados. Priorizar claridad, prueba social real y menos fricción.
