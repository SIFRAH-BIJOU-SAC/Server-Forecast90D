# Instalación en IIS · lo que debe hacer TI

## 1. Requisitos del servidor

| Requisito | Para qué |
|---|---|
| IIS + HttpPlatformHandler 1.2 | Arranca la app (`iniciar_servidor.py`) |
| Python 3.14 (`py -3.14`) | Entorno de la app (`requirements.txt`, versiones fijas con hashes) |
| **URL Rewrite (obligatorio)** | Reemplaza `X-Forwarded-For` por la IP real de la conexión. Sin él, `instalar.ps1` se detiene sin cambiar nada |

Instalar: `.\instalar.ps1 -Sitio DashboardPronostico -HostName <nombre> -CertThumbprint <huella>` (como administrador).
No copiar `web.config` a mano: el instalador agrega la regla de IP real y la marca `APP_IP_REAL_IIS=1`.
Sin ellas, la app ignora la IP, lo registra como error al arrancar y cuenta los intentos solo por cuenta.

## 2. Máximo de 5 intentos de ingreso: dos partes

| Qué falla | Dónde ocurre | Quién lo limita |
|---|---|---|
| Contraseña errada | En Microsoft (nunca llega a la app) | **Smart Lockout de Entra ID: TI debe fijar el umbral de bloqueo en 5** (Entra ID → Seguridad → Métodos de autenticación → Protección con contraseña → «Umbral de bloqueo» = 5 [ruta del portal NO VERIFICADA]; duración a criterio de TI, p. ej. 15 min = 900 s) |
| Cuenta que no es de Sifrah, invitada, de otro inquilino | En la app | La app: 5 rechazos por cuenta en 15 min → la cuenta queda bloqueada 15 min |
| Muchos rechazos desde una misma IP | En la app | Tope técnico alto por IP (`APP_INGRESO_TOPE_IP`, 50 en 15 min) contra ataques automatizados; no afecta a una oficina con NAT |

Un ingreso vencido o abierto en dos pestañas no cuenta como intento.
Smart Lockout requiere licencia Entra ID P1 o superior para cambiar el umbral (NO VERIFICADO para el inquilino de Sifrah: confirmar con TI).
