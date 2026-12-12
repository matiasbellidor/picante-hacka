# Recursos de seguridad (security-skills/)

Este repo incluye tres referencias de seguridad de aplicaciones como submódulos git, para usar durante el desarrollo y antes de que el ecommerce sea escaneado.

## 1. `security-skills/secure-agent-playbook` (OWASP)
Guías concisas por tema puntual de seguridad de aplicaciones. Las más relevantes para este proyecto: inyección (SQL/NoSQL), XSS, autenticación y manejo de sesiones.

## 2. `security-skills/PayloadsAllTheThings`
Lista de payloads y técnicas de bypass para pentest/CTF. Útil para probar el ecommerce como lo haría un atacante: inyección SQL, XSS, bypass de autenticación, manipulación de precios/cupones en checkout, IDOR en "mis pedidos", subida de archivos en el panel admin, etc.

## 3. `security-skills/CheatSheetSeries` (OWASP)
18+ cheat sheets, desde escaneo de dependencias vulnerables hasta prompt injection. Cubre: validación de input, autenticación, gestión de sesiones, control de acceso (IDOR), subida de archivos, CSRF, cabeceras de seguridad, y más — todo relevante para los 10 requisitos funcionales del hackathon (login, carrito, cupones, checkout, pedidos propios, panel admin).

## Cómo clonar este repo con los submódulos

```bash
git clone --recurse-submodules <url-del-repo>
# o si ya clonaste sin submódulos:
git submodule update --init --recursive
```

## Aplicación sugerida en este proyecto

- Login/logout, sesiones → `secure-agent-playbook` + `CheatSheetSeries` (Authentication, Session Management)
- Checkout/cupones/pago → validar todo del lado del servidor (ver Requisitos); revisar cheatsheet de Input Validation e IDOR
- Panel admin y subida de imágenes → File Upload Cheat Sheet, Access Control
- Reseñas de productos (texto libre) → XSS Prevention Cheat Sheet
- Pruebas activas de los puntos anteriores → payloads de `PayloadsAllTheThings`
