# Ideas de seguridad — Picanthon 2026

Resumen de todo lo investigado para el equipo. Está escrito para leerlo rápido.

**Estado:** completo, 17 temas investigados.

**Sobre las fuentes:** la investigación se hizo con agentes de IA buscando en la web. Los repos de GitHub citados se comprobaron (existen). Los datos de precios y de productos comerciales salen de páginas de los propios vendedores y no se revisaron uno por uno. Lo marcado "(sin verificar)" no se confirmó.

---

## 1. Lo que importa para ganar (leer primero)

Cómo funciona la competencia, según la [página oficial](https://picanthon-cyber.vercel.app/) y el archivo `Requisitos`:

- Se construye una **tienda online con 10 funciones obligatorias**.
- Un mentor recorre cada función. **Cada una que falla resta 5 puntos.** Con más de 2 faltantes no se puede subir al podio.
- Faraday **ataca la tienda** y devuelve lo que encontró. Después se arregla, primero lo más grave.
- Demo final: **3 minutos en vivo, "una falla y cómo la cerraste"**.
- Los extras **no suman puntos**. Todo lo que esté online se escanea, así que **un extra mal hecho suma hallazgos**.

**Conclusión:** gana la tienda completa y segura por dentro. Un proxy o WAF delante no suma puntos y no arregla las fallas: solo las tapa.

---

## 2. Checklist: cómo proteger cada función

### Reglas para toda la tienda

1. **Nunca confiar en lo que manda el navegador.** Precio, total, descuento, rol y "pagado" se deciden en el servidor.
2. **Consultas a la base siempre con parámetros** (`?` o `$1`). Nunca armar el SQL pegando texto del usuario.
3. **Contraseñas con bcrypt o argon2**, nunca en texto plano.
4. **Cookie de sesión con `HttpOnly`, `Secure` y `SameSite`.** El logout tiene que cerrar la sesión de verdad en el servidor.
5. **Errores genéricos.** Sin modo debug ni errores técnicos visibles.
6. **Claves en variables de entorno**, nunca en el repo (este repo es público).
7. **Protección CSRF** en todos los formularios que cambian algo.
8. **Headers de seguridad:** CSP, HSTS, `X-Frame-Options`, `X-Content-Type-Options`.
9. **Dependencias actualizadas:** correr `npm audit` o `pip-audit`.

### Función por función

| # | Función | Cómo protegerla |
|---|---|---|
| 1 | Registro, login, logout | Contraseña hasheada. Límite de intentos por IP y por cuenta. El mismo mensaje de error si falla el email o la clave. |
| 2 | Catálogo y búsqueda | Consulta con parámetros. Mostrar el texto buscado escapado. |
| 3 | Detalle de producto | El id se valida como número. Si no existe, 404 sin detalles técnicos. |
| 4 | Carrito | Guardar solo producto y cantidad. Precio y total salen de la base. Cantidad mayor a 0 y menor o igual al stock. |
| 5 | Cupón | Se valida en el servidor. Un cupón por pedido y un uso por cuenta. No se puede aplicar dos veces. El total nunca queda negativo. |
| 6 | Checkout y pago | La orden pasa a "pagada" **solo** cuando la pasarela lo confirma al servidor (webhook con firma verificada). Nunca por la página de "gracias". Verificar que el monto pagado sea el de la orden. |
| 7 | Mis pedidos | `WHERE id = ? AND usuario_id = ?`, siempre con el usuario de la sesión. |
| 8 | Perfil y dirección | Aceptar solo los campos permitidos (lista blanca). Nadie puede mandar `rol=admin`. |
| 9 | Reseñas | Solo usuarios logueados. El texto se muestra escapado, sin HTML. Límite de largo. |
| 10 | Panel de admin | Revisar el rol **en el servidor, en cada ruta** de admin. Esconder el botón no alcanza. |
| 10 | Imágenes de productos | Solo jpg, png o webp. Límite de tamaño. Renombrar con un nombre al azar. Nada de esa carpeta se ejecuta. |

### Antes de publicar la tienda

Errores de configuración que un auditor encuentra enseguida:

1. **Claves secretas en el navegador.** En Next.js, todo lo que empieza con `NEXT_PUBLIC_` queda visible en el JavaScript.
2. **Clave de servicio de la base en el cliente** (en Supabase, `service_role`): se saltea todos los permisos.
3. **Tablas sin permisos por fila** (RLS en Supabase): cualquiera las lee y escribe con la clave pública.
4. **Versiones de prueba públicas** (previews): activar la protección de despliegues.
5. **Base de datos abierta a internet.** Tiene que aceptar conexiones solo desde el servidor.
6. **Login sin límite de intentos.**
7. **Sobras online:** borrar despliegues, ramas y servicios que no se usen. Todo lo que esté online se escanea.

---

## 3. Qué va a atacar Faraday

| Función | Ataque probable |
|---|---|
| Búsqueda | Inyección SQL |
| Carrito y checkout | Cambiar el precio o mandar cantidad negativa |
| Cupón | Usarlo varias veces, adivinar códigos |
| Pago | Marcar la orden como "pagada" sin pagar |
| Mis pedidos | Cambiar el número de la URL y ver pedidos de otros (IDOR) |
| Perfil | Mandar `rol=admin` en el formulario |
| Reseñas | Meter código JavaScript (XSS) |
| Admin | Entrar siendo cliente |
| Imágenes | Subir un archivo peligroso |
| Login | Fuerza bruta, tokens falsos |
| Todo el sitio | Buscar `/.env`, `/.git`, backups, errores con detalles |

---

## 4. Ideas de empresas que se pueden copiar en el código

Salen de mirar qué hacen los productos comerciales. Ninguna requiere comprar nada.

- **Verificar dueño en todo:** pedido, carrito, reseña y perfil se buscan siempre con el usuario de la sesión.
- **Límite de intentos de login** por IP y por cuenta. Más sospecha si cambia el dispositivo o la IP.
- **Cupones:** uno por pedido, un uso por cuenta, validado en el servidor.
- **Stock:** reserva con vencimiento y tope por cuenta, para que nadie vacíe el stock llenando carritos.
- **Lista positiva:** validar tipo, largo y formato de cada campo. Rechazar el resto.
- **Checkout:** header CSP estricto y SRI en los scripts externos (protege contra robo de tarjetas por scripts de terceros).
- **Puntaje acumulado ("penalty box", idea de Akamai):** cada cosa rara suma puntos a la IP o sesión. Al pasar el umbral, bloqueo temporal.
- **Alerta de IDOR:** avisar si una cuenta pide muchos ids distintos en poco tiempo.

---

## 5. Herramientas que se pueden sumar hoy

Cuidado: son extras. No suman puntos, pueden romper funciones y también se escanean. Probar el flujo de compra completo después de activar cualquiera.

| Herramienta | Qué es | Qué bloquea | Riesgo |
|---|---|---|---|
| [Aikido Zen](https://github.com/AikidoSec/firewall-node) ([Python](https://github.com/AikidoSec/firewall-python)) | Librería dentro de la app, open source | Inyección SQL y NoSQL, comandos, path traversal, SSRF | Por defecto solo detecta (hay que activar el bloqueo). No cubre XSS ni lógica de negocio. Corre en el mismo proceso: un bug suyo tira la tienda. |
| [Arcjet](https://docs.arcjet.com/shield/concepts) | Librería + su nube, plan gratis | Rate limit y bots | No mira el cuerpo del pedido. No bloquea el primer pedido sospechoso, solo los siguientes. |
| AWS CloudFront plan Free + AWS WAF | WAF en la nube delante de la tienda | Reglas OWASP gestionadas, rate limit | Pide cambiar el DNS. Si el servidor sigue accesible directo, el atacante se saltea el WAF. |
| Cloudflare plan gratis | Proxy en la nube delante de la tienda | Vulnerabilidades famosas, bots simples, 1 regla de rate limit, contraseñas filtradas en el login | En el plan gratis casi no cubre inyección SQL ni XSS genéricos. Pide dominio propio (cambiar los nameservers). Si el servidor es accesible directo, se saltea. |
| [Turnstile](https://developers.cloudflare.com/turnstile/plans/) (Cloudflare) | Reemplazo del CAPTCHA, gratis | Bots en login y registro | Funciona sin poner el proxy de Cloudflare. Hay que validarlo también en el servidor. |
| Firewall de Vercel (plan Hobby) | Viene con el hosting | DDoS, 3 reglas propias (1 de rate limit), protección de bots | No trae reglas OWASP en el plan gratis. Confirmar con los organizadores si se puede frenar al escáner con desafíos. |

**Proxy en el medio vs. protección desde adentro:** el proxy lee el pedido antes de que llegue a la app y adivina, por el texto, si es un ataque. La librería dentro de la app ve además la consulta SQL real que se va a ejecutar, por eso acierta más. Ninguna de las dos reemplaza las consultas con parámetros.

---

## 6. Las 10 ideas de proyecto investigadas

Puntajes de 1 a 5, estimados por la investigación. La última columna es la recomendación con las reglas de hoy.

| Idea | Qué resuelve | Factible en 9 h | Impacto en demo | ¿Sirve hoy? |
|---|---|---|---|---|
| Proxy trampa (honeypot) | Desvía al atacante a una copia falsa y registra todo | 4 | 5 | **No.** Faraday tiene que auditar la tienda real. |
| WAF clásico (Coraza + reglas OWASP) | Detecta SQLi, XSS y path traversal con puntaje | 4 | 2 | Solo como extra, y no suma puntos. |
| Detección y explicación con IA | Un LLM explica el ataque y propone el parche | 4 | 5 | Útil a las 17 hs para entender el reporte. |
| Bots y fuerza bruta | Rate limit, huellas, respuestas lentas a bots | 4 | 4 | **Sí, la parte de rate limit**, dentro de la tienda. |
| Parche virtual automático | Regla en el proxy que tapa la falla al instante | 4 | 5 | No. Piden cerrar la falla en el código. |
| Seguridad de APIs | Frena ver datos ajenos, tokens falsos, datos de más | 4 | 5 | **Sí, las ideas**, aplicadas en el código. |
| Filtrar lo que sale (DLP) | Oculta datos personales, claves y errores en las respuestas | 4 | 4 | **Sí:** no devolver campos de más ni errores. |
| Firewall para chatbots/IA | Frena inyección de instrucciones a un chatbot | 4 | 5 | No aplica: la tienda no tiene chatbot. |
| Stack técnico | FastAPI + httpx, o Go + Coraza | — | — | Solo si se hace el proxy. |
| Qué gana hackathons | Demo en vivo, impacto real, seguridad bien hecha | — | — | **Sí**, ver sección 9. |

### Notas por idea

**Proxy trampa.** Ya existen proyectos parecidos: [Galah](https://github.com/0x4D31/galah) y [Beelzebub](https://github.com/beelzebub-labs/beelzebub) (honeypots con LLM), [SNARE](https://github.com/mushorg/snare) (clona páginas), [mimicry](https://github.com/chaitin/mimicry) (una regla del WAF desvía a un señuelo), [ShadowGate](https://github.com/gensecaihq/shadowgate), [Beyond-blocker](https://github.com/vabhavcoder/Beyond-blocker) (casi la misma idea, en Python). Problemas: un usuario normal puede caer en la copia falsa, el atacante tiene que quedarse siempre en la copia, y la copia tiene que ser igual a la real. Lo que casi nadie hace: después de registrar el ataque, proponer el arreglo en el código.

**WAF clásico.** [Coraza](https://github.com/corazawaf/coraza) es un WAF en Go que se usa como librería. Las reglas [OWASP CRS](https://github.com/coreruleset/coreruleset) suman puntos por petición ([cómo funciona el puntaje](https://coreruleset.org/docs/2-how-crs-works/2-1-anomaly_scoring/)). Conviene reutilizar esas reglas y no escribir las propias. No hay un paquete estable para Python: hay que usar Go.

**IA para explicar ataques.** Diseño recomendado: reglas rápidas deciden en línea, y un LLM analiza después, solo lo sospechoso. El LLM explica, nunca decide. Riesgo: el atacante puede escribir instrucciones para el LLM dentro de su propio ataque, así que hay que tratar los registros como datos no confiables.

**Bots.** Herramientas: [Anubis](https://github.com/TecharoHQ/anubis) (prueba de trabajo antes de entrar), [Fingerproxy](https://github.com/wi1dcard/fingerproxy) (huella TLS del cliente), [CrowdSec](https://github.com/crowdsecurity/crowdsec) (banea IPs leyendo logs). Bloquear por el nombre del programa (User-Agent) es fácil de esquivar.

**Parche virtual.** Es una regla que bloquea un ataque concreto sin tocar el código ([guía de OWASP](https://owasp.org/www-community/Virtual_Patching_Best_Practices)). Sirve de puente, pero es temporal. Riesgos: reglas demasiado amplias que bloquean usuarios buenos.

**Seguridad de APIs.** Un WAF busca texto "malo". Pedir `/pedidos/43` con un token válido es un pedido perfectamente normal: el WAF no sabe de quién es el pedido 43. Eso solo se arregla en el código. Herramientas: [Akto](https://github.com/akto-api-security/akto), [Wallarm API Firewall](https://github.com/wallarm/api-firewall). Para practicar: [crAPI](https://github.com/OWASP/crAPI), [VAmPI](https://github.com/erev0s/VAmPI).

**Filtrar lo que sale.** Patrones de claves filtradas: [Gitleaks](https://github.com/gitleaks/gitleaks). Headers recomendados: [guía de OWASP](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html). Lo aplicable hoy: no devolver nunca `password`, hashes ni claves, y quitar los headers que delatan la tecnología (`Server`, `X-Powered-By`).

**Firewall para IA.** Proyectos: [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails), [PurpleLlama](https://github.com/meta-llama/PurpleLlama) (Llama Guard y Prompt Guard). Solo aplica si se suma un chatbot, y un chatbot sería un extra más para atacar.

---

## 7. Qué hacen las empresas hoy

### Las tres nubes

| Producto | Qué hace en el medio | Lo distinto | Costo aproximado |
|---|---|---|---|
| AWS WAF | Reglas OWASP gestionadas, rate limit, CAPTCHA | Control de bots, anti-DDoS de capa 7, protección de robo de cuentas | Tiene opción gratis con el plan Free de CloudFront |
| Azure WAF | Reglas gestionadas + control de bots | Inteligencia de amenazas de Microsoft | Sin plan gratis, caro |
| Google Cloud Armor | Reglas preconfiguradas, rate limit, reCAPTCHA | Protección adaptativa con aprendizaje automático | Sin plan gratis (sin verificar) |

Links: [precios AWS WAF](https://aws.amazon.com/waf/pricing), [precios CloudFront](https://aws.amazon.com/cloudfront/pricing/), [Azure Front Door](https://azure.microsoft.com/en-us/pricing/details/frontdoor/), [Cloud Armor](https://docs.cloud.google.com/armor/docs/armor-enterprise-overview).

### WAF empresariales clásicos

| Empresa | Qué hace en el medio | Lo que la distingue |
|---|---|---|
| Akamai | Puntaje de riesgo por pedido, no solo bloquear o permitir | "Penalty box": castiga un rato al cliente que disparó un bloqueo |
| Imperva (Thales) | WAF + bots + API + protección de cuentas y de scripts del navegador | Todo en una plataforma |
| F5 | WAF con detección de ataques por comportamiento | Escáner propio que genera parches virtuales |
| Radware | Aprende el tráfico normal y arma sola la lista de lo permitido | Firewall para LLM incluido |
| Barracuda | Firmas + lista positiva + anomalías | Configura CSP y SRI automáticamente |

Tendencias 2025-2026: todo en uno (WAF + API + bots + DDoS), y más foco en bots y agentes de IA, porque las firmas solas ya no alcanzan.

### Nueva generación (más cerca del código)

| Producto | Dónde corre | Qué hace | ¿Gratis? |
|---|---|---|---|
| Fastly Next-Gen WAF | En el borde o como módulo en el servidor | WAF sin expresiones regulares | Pago |
| Wallarm | Nodo en línea o en el borde | WAF + APIs | Tiene plan gratis |
| [open-appsec](https://github.com/openappsec/openappsec) | Complemento de NGINX, Kong o Envoy | WAF con aprendizaje automático | Sí, open source |
| Datadog AAP | Dentro de la app | Intercepta cada consulta SQL | Pago |
| Contrast ADR | Agente en la app | Protección desde adentro + alertas | Pago |
| Aikido Zen | Librería en la app | Bloquea inyecciones | Sí, open source |
| Arcjet | Librería + su nube | Rate limit, bots | Tiene plan gratis |

### Anti-bots, anti-fraude y APIs

| Empresa | Problema que ataca | Cómo lo detecta |
|---|---|---|
| DataDome | Bots, robo de cuentas | Huella del dispositivo + comportamiento + reputación de IP |
| HUMAN | Cuentas falsas, abuso de cupones, acaparamiento | Huella, ritmo de registros, movimiento del mouse |
| Kasada | Bots de compra | Desafío invisible, sin CAPTCHA |
| Arkose Labs | Robo de cuentas, abuso de promos | Id de dispositivo persistente; desafío que se endurece |
| Salt Security | Un usuario pide datos de otro, APIs ocultas | Línea base de lo normal por usuario |
| Akamai API Security | Descubrir APIs, abuso de lógica | Línea base + anomalías |
| Cequence | Abuso de lógica, prueba de tarjetas robadas | Aprende el flujo normal de cada app |

Abusos típicos de una tienda que frenan estas empresas:

- Probar contraseñas filtradas en el login.
- Crear cuentas falsas para repetir cupones.
- Adivinar códigos de cupón.
- Llenar carritos para agotar el stock.
- Cambiar el id para ver pedidos ajenos.
- Probar tarjetas robadas en el pago.

### Cloudflare

- Es un proxy: el visitante habla con Cloudflare, y Cloudflare con el servidor.
- **WAF:** bloquea pedidos con ataques conocidos. En los planes caros, un modelo les pone puntaje.
- **Bots:** desafía a los bots simples. Turnstile reemplaza al CAPTCHA.
- **Rate limit:** frena ráfagas, como la fuerza bruta al login.
- **Contraseñas filtradas:** avisa si alguien usa en el login una contraseña que ya se filtró.
- **Lo nuevo (2026, según su blog):** mira el pedido y la respuesta juntos, y puede tapar la respuesta de un ataque que funcionó. "AI Labyrinth" manda a los crawlers de IA a páginas falsas.
- **Gratis:** reglas básicas, 1 regla de rate limit, reglas propias, Turnstile. **De pago:** reglas completas y OWASP (plan Pro), puntaje con IA y control de bots avanzado (planes empresa).

Links: [WAF por plan](https://developers.cloudflare.com/waf/), [reglas gestionadas](https://developers.cloudflare.com/waf/managed-rules/), [proteger el servidor de origen](https://developers.cloudflare.com/fundamentals/security/protect-your-origin-server/), [AI Labyrinth](https://blog.cloudflare.com/ai-labyrinth/).

### Protección incluida en los hostings (planes gratis)

| Plataforma | Gratis y automático | Hay que activarlo a mano |
|---|---|---|
| Vercel | Anti-DDoS; versiones de prueba con login | 3 reglas de firewall (1 de rate limit), protección de bots, modo ataque. Sin reglas OWASP en el plan gratis |
| Netlify | Versiones de prueba privadas | 2 reglas por IP o país, 2 rate limits por código. WAF solo en plan empresa |
| Render | Anti-DDoS | Sin WAF (sin verificar). La base Postgres queda abierta a internet por defecto |
| Railway | Anti-DDoS básico; base privada | Modo "bajo ataque" (bloquea APIs) |
| Fly.io | Anti-DDoS básico | Sin WAF (sin verificar) |
| Supabase | Permisos por fila (RLS) solo en tablas creadas desde el panel | RLS en tablas creadas por SQL |
| Neon | Conexión cifrada obligatoria | Lista de IPs permitidas solo en plan de pago |

Mejor opción según la investigación: **Vercel plan Hobby, con la base accedida solo desde el servidor.** Igual no frena inyección SQL ni XSS: eso lo resuelve el código.

Links: [firewall de Vercel](https://vercel.com/docs/vercel-firewall/vercel-waf), [protección de despliegues](https://vercel.com/docs/deployment-protection), [variables de entorno en Next.js](https://nextjs.org/docs/app/guides/environment-variables), [claves de Supabase](https://supabase.com/docs/guides/api/api-keys), [asegurar la API de Supabase](https://supabase.com/docs/guides/api/securing-your-api), [Postgres en Render](https://render.com/docs/postgresql-creating-connecting).

### Empresas de trampas (honeypots)

| Empresa | Qué trampa pone | Dónde |
|---|---|---|
| Thinkst Canary / [Canarytokens](https://github.com/thinkst/canarytokens) | Equipos señuelo y datos trampa (claves falsas, links, documentos) | Red, datos |
| Zscaler Deception | Apps web y VPN falsas | Red, web |
| SentinelOne, Proofpoint, Acalvio | Credenciales y cuentas falsas | Identidad, equipos |
| CounterCraft, Tracebit | Copia falsa del entorno; API o login falso | Web, nube |
| Cloudflare AI Labyrinth | Links invisibles a páginas falsas | Web |
| Akamai, Radware | Contenido falso para bots | Web |

**¿Alguien desvía a una copia falsa, como la idea original?** Akamai y Radware sí, pero contra bots. Clonar la tienda y desviar a personas sospechosas solo aparece en papers y proyectos abiertos, no como producto. Lo que más se usa en producción son los datos y credenciales trampa.

**Trampas de 15 minutos dentro de la tienda:**

- Rutas `/admin-viejo` o `/.env` falsas que registran la IP y avisan.
- Una ruta trampa en `robots.txt`.
- Un campo oculto en los formularios: si llega con datos, es un bot.
- Un usuario trampa: cualquier intento de login con él es un ataque.

Ganancia: aviso temprano, casi sin falsos positivos.

**Riesgos con un auditor mirando:**

- La trampa es código nuevo. Un bug ahí es un hallazgo real.
- El auditor puede anotarla como exposición. Hay que documentarla y avisar a los jueces.
- No reemplaza arreglar las fallas.
- Nunca poner datos reales en una trampa.

Links: [engaño en apps web, OWASP](https://community.owasp.org/controls/WebAppDeception), [OWASP AppSensor](https://owasp.org/www-project-appsensor/), [Canary](https://canary.tools/).

---

## 8. Lo que ningún WAF o proxy resuelve

Esto hay que arreglarlo en el código, sí o sí:

- **Lógica de negocio:** precios, cantidades o cupones manipulados.
- **Permisos rotos:** ver el pedido de otro cambiando un id, o entrar al admin siendo cliente.
- **Sesiones y contraseñas débiles.**
- **Claves expuestas** y paneles de admin abiertos.
- **Inyecciones disfrazadas:** las firmas se esquivan con otra codificación. Hay que usar consultas con parámetros y escapar la salida.

---

## 9. Plan para las 17 hs y para la demo

**Cuando llegue el reporte de Faraday:**

1. Ordenar los hallazgos por gravedad. Primero lo crítico: pagos, pedidos ajenos, inyección SQL, admin.
2. Un arreglo por commit, con un mensaje claro.
3. Por cada arreglo, anotar tres líneas: **la falla, cómo se explotaba, cómo se cerró**. Eso es lo que pide la demo.
4. Volver a probar las 10 funciones después de cada arreglo, para no romper nada.

**Demo de 3 minutos:**

1. Mostrar la falla funcionando (antes).
2. Mostrar el cambio en el código.
3. Repetir el ataque y mostrar que ya no funciona (después).

**Errores a evitar:**

- Tapar la falla con un proxy en vez de arreglarla. Piden "cómo la cerraste".
- Bloquear tanto que fallen los usuarios normales.
- Depender del wifi o de algo que no se probó.
- Pasarse de los 3 minutos.

**Si sobra tiempo:** un registro de peticiones dentro de la tienda (qué IP, qué ruta, qué mandó) permite mostrar en la demo cómo fue el ataque real. Es más seguro que un proxy aparte, porque no agrega nada nuevo online.

---

## 10. Machine learning: ¿conviene hoy?

**No como bloqueo en vivo.** No suma puntos, agrega algo más para escanear y no ve las fallas de lógica.

| Opción | Qué detecta | Riesgo |
|---|---|---|
| Reglas simples | Inyección SQL, XSS y path traversal obvios | Puede marcar reseñas legítimas |
| [libinjection](https://github.com/libinjection/libinjection) | Inyección SQL y XSS, mirando la estructura del texto | La versión para Python es vieja |
| Clasificador propio | Ataques parecidos a los del dataset de entrenamiento | Se lleva horas y puede romper login o pago |
| Modelo de lenguaje, fuera de línea | Fallas de permisos y de lógica, revisando el código | Da falsos positivos: hay que verificar a mano |

**Por qué no:**

- Los números de precisión altos engañan: los datasets públicos son viejos o sintéticos.
- Se esquiva disfrazando el ataque ([WAF-A-MoLE](https://arxiv.org/abs/2001.01952)).
- Un pedido con id ajeno, precio cambiado o cupón repetido tiene forma normal. Ningún clasificador lo ve.

**Dónde la IA sí suma hoy:**

- Revisar el código buscando una clase de falla por vez.
- A las 17 hs: explicar el reporte de Faraday y proponer arreglos, que se verifican a mano.

**Si igual quieren ML:** entrenarlo aparte y que solo puntúe el registro, sin bloquear nunca. Dataset para empezar: [HttpParamsDataset](https://github.com/Morzeux/HttpParamsDataset).

Más ideas, tomadas de otros dos proyectos: [REAPER_IMMUNE.md](REAPER_IMMUNE.md). La idea para vender: [PITCH.md](PITCH.md).
