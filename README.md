# Dashboard de pronóstico de ventas · publicación en IIS

Aplicación web interna: backend FastAPI (Python) + frontend React, con ingreso por Microsoft Entra ID (cuentas @sifrah.com).
En el servidor corre detrás de IIS con HttpPlatformHandler. Todos los comandos son de PowerShell **como administrador**,
desde la carpeta del repositorio (en adelante `C:\apps\dashboard`; puede ser otra).

## 1. Requisitos del servidor

| Requisito | Para qué |
|---|---|
| Windows Server con IIS | Sitio web |
| [HttpPlatformHandler 1.2](https://www.iis.net/downloads/microsoft/httpplatformhandler) | IIS arranca la app de Python |
| [URL Rewrite](https://www.iis.net/downloads/microsoft/url-rewrite) (**obligatorio**) | Entrega a la app la IP real del cliente. Sin él, el instalador se detiene sin cambiar nada |
| Python 3.14 (lanzador `py -3.14`) | Entorno de la app |
| [ODBC Driver 18 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server) | Consulta diaria de la venta real al DWH |
| Certificado HTTPS del nombre del sitio (huella) | El ingreso exige HTTPS |
| Acceso de red del servidor al SQL Server del DWH | Tarea diaria de la venta |

## 2. Registrar la app en Entra ID (TI)

1. Registro de aplicación de **un solo inquilino** (Sifrah).
2. URI de redirección (web): `https://<nombre-del-sitio>/api/auth/callback`.
3. Crear un secreto de cliente.
4. Anotar: id del inquilino, id de la aplicación (cliente) y el secreto. Van en el `.env` (paso 4).
5. Bloqueo por contraseña errada (5 intentos): se configura en Entra (Smart Lockout). Detalle en [iis/LEEME_instalacion.md](iis/LEEME_instalacion.md).

## 3. Primera instalación

```powershell
# 3.1 Código, frontend ya compilado (frontend\dist) y datos iniciales (datos\)
git clone <url-del-repositorio> C:\apps\dashboard
cd C:\apps\dashboard

# 3.2 Los datos los cambia el servicio cada día: git no debe tomarlos como cambios locales (ver § 8)
git update-index --skip-worktree (git ls-files datos/app.sqlite datos/publicado)

# 3.3 Entorno de Python, sitio, grupo de aplicaciones, permisos y web.config
cd iis
.\instalar.ps1 -Sitio DashboardPronostico -HostName <nombre-del-sitio> -CertThumbprint <huella-del-certificado>
cd ..
```

El repositorio trae todo lo necesario para arrancar: el frontend compilado (`frontend\dist`), el pronóstico de partida
(`datos\base\`), la configuración de tiendas (`datos\app.sqlite`) y la versión publicada vigente (`datos\publicado\`).
No hace falta Node.js en el servidor ni copiar nada a mano.

`instalar.ps1` crea `.venv` e instala `requirements.txt` (versiones fijas con hashes). También crea el sitio y su grupo de aplicaciones, y da permisos de lectura sobre la carpeta y de escritura solo sobre `datos\`. Arma `iis\sitio\web.config`, que es la única carpeta física del sitio: IIS nunca sirve el `.env`, el código ni los datos. **No copiar `iis\web.config` a mano.**

## 4. Configurar el `.env`

```powershell
Copy-Item .env.ejemplo .env
notepad .env
```

| Variable | Valor |
|---|---|
| `APP_ENTRA_TENANT_ID`, `APP_ENTRA_CLIENT_ID`, `APP_ENTRA_CLIENT_SECRET` | Los del paso 2 |
| `APP_URL_PUBLICA` | `https://<nombre-del-sitio>` (sin `/` al final) |
| `APP_ADMINS` | Correos con rol administrador, separados por coma |
| `SIFRAH_SQL_SERVER`, `SIFRAH_SQL_DATABASE` | Servidor y base del DWH |
| `SIFRAH_SQL_USER`, `SIFRAH_SQL_PASSWORD` | Usuario de solo lectura. Vacíos = autenticación de Windows con la identidad del grupo de aplicaciones (hacia otro servidor viaja como la cuenta de equipo del servidor) |

El resto trae valores por defecto, explicados en el mismo archivo. El `.env` no se sube nunca al repositorio: ya está en `.gitignore`.

## 5. Datos

Vienen en el repositorio (paso 3.1). Desde que arranca, el servicio los actualiza solo: la venta real de cada día crea
una versión nueva en `datos\publicado\` (esas versiones nuevas no van a git) y los cambios de Administración quedan en
`datos\app.sqlite`. Si el sitio responde 503 en `/api/...`, revisar que el grupo de aplicaciones pueda escribir en `datos\`:

```powershell
icacls C:\apps\dashboard\datos /grant "IIS AppPool\DashboardPronostico:(OI)(CI)M" /T /Q
```

## 6. Arrancar y comprobar

```powershell
cd C:\apps\dashboard\iis
.\iniciar.ps1 -Sitio DashboardPronostico
```

Debe responder `OK: https://<nombre-del-sitio>/salud responde.` Luego:

1. Abrir `https://<nombre-del-sitio>` e ingresar con una cuenta @sifrah.com.
2. Ingresar con un correo de `APP_ADMINS` y abrir **Administración**: debe verse el botón **Actualizar ventas**.
3. Pulsar **Actualizar ventas** una vez. Si responde bien, arriba debe decir «Venta al» con la fecha de ayer. Si falla, el mensaje dice por qué (casi siempre es la conexión al SQL Server o el driver ODBC).

## 7. Venta real diaria (automática)

El propio servicio trae la venta real del DWH todos los días a las **08:30**, con reintentos a las 09:00 y a las 10:00 si la anterior falló. No hace falta el Programador de tareas de Windows: **no** usar `backend\jobs\registrar_tarea_venta.ps1`. Se controla en el `.env` con `APP_TAREA_VENTA`, `APP_VENTA_HORAS` y `APP_VENTA_TIMEOUT_MIN`. Si un día falla, un administrador puede lanzarla con el botón **Actualizar ventas**.

**Subir pronóstico al DWH** (Administración, solo botón, sin horario): escribe el pronóstico bottom de hoy al último día del pronóstico en `SIFRAH_DWH.dbo.FACT_UNIDADES_PROYECTADAS_DS` (borra esas fechas y las vuelve a escribir). El usuario SQL del `.env` necesita permiso de **DELETE e INSERT** (y SELECT) en esa tabla. Tope de tiempo: `APP_SUBIDA_DWH_TIMEOUT_MIN` (30).

## 8. Actualizar a una versión nueva del código

```powershell
cd C:\apps\dashboard
git pull
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd iis; .\iniciar.ps1 -Sitio DashboardPronostico -Reciclar
```

`-Reciclar` reinicia la app sin cortar sesiones: viven en `datos\app.sqlite`, así que nadie tiene que volver a ingresar. Si solo cambió el `.env`, basta el último comando.

**Datos y `git pull`:** en el servidor, `datos\app.sqlite` y `datos\publicado\` son los datos vivos del servicio (paso 3.2: git
no los toma como cambios). Por eso, quien mantiene el repositorio **no debe volver a subir** esos archivos después del primer
commit: si los cambia, `git pull` en el servidor se detiene con un error en vez de pisar los datos vivos. Lo que sí se puede subir
cuando cambia es `datos\base\` (pronóstico nuevo de una línea), y después, en el servidor, publicar.

**Frontend:** `frontend\dist` va compilado en el repositorio. Quien cambie el frontend lo compila antes del commit
(`cd frontend; npm ci; npm run build`, con Node.js 22.12 o superior).

## 9. Dónde mirar si algo falla

| Síntoma | Dónde |
|---|---|
| El sitio no arranca (502 o 503 de IIS) | `datos\registros\uvicorn*.log` |
| «El sitio aún no está publicado» | Falta `frontend\dist\index.html` (el clon no trajo el frontend compilado) |
| Página en blanco | F12 → Consola y Red. Si `/assets/index-….js` da 404: el sitio quedó publicado bajo una subruta (p. ej. `https://servidor/dashboard/`); la app necesita su propio sitio o nombre en la raíz (`https://<nombre-del-sitio>/`). Si `/api/...` da 503: permisos sobre `datos\` (paso 5) |
| No deja ingresar | URI de redirección en Entra = `APP_URL_PUBLICA` + `/api/auth/callback`; `APP_HTTPS=1` y el sitio en HTTPS |
| La venta no se actualiza | Administración → **Actualizar ventas** (muestra el error); driver ODBC 18 y acceso de red al SQL Server |
| La descarga del tablero en HTML tarda | Normal la primera vez después de cada actualización de venta: se arma una vez y queda guardada |

Contrato técnico de la API y de los datos: [CONTRATO.md](CONTRATO.md).
