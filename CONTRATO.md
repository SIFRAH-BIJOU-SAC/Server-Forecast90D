# Dashboard de pronóstico · contrato entre piezas (v1, 10-12-2026)

Decisión #98 (`docs/decisiones/tablero.md`). Este contrato lo fija el orquestador; cada ejecutor construye **solo su carpeta** y respeta estas interfaces. Si una interfaz no alcanza, se reporta, no se cambia por cuenta propia.

## 1. Qué es

- **Usuarios:** web React + FastAPI que reemplaza al HTML `tablero/new/pronostico_niveles.html`. Ingreso con Entra ID, solo @sifrah.com.
- **Roles:**
  - `admin`: correos en `APP_ADMINS` del `.env`.
  - `usuario`: toda otra cuenta @sifrah.com, solo lectura.
- **Pronóstico:** queda fijo, con fecha de control «Último pronóstico» = `APP_ULTIMO_PRONOSTICO` (hoy 2026-12-10).
- **Tarea diaria** (08:30, después de la carga de las 08:00):
  - trae la venta real (documentos 2, 4 y 5) y, por separado, TK-FACTURA (1). El KPI de Pronóstico muestra `kpis.real_factura` con los mismos filtros, días y moneda, solo si es distinto de cero y sin sumarlo a la venta real.
  - recalcula las métricas;
  - publica una nueva versión de los datos.
  - **Vía vigente (12-12-2026): tarea interna del servicio** (`backend/app/reparto/tarea_venta.py`), no el Programador de tareas de Windows. Cada worker revisa el horario; una sola corrida a la vez en todo el servidor (transacción en `app.sqlite` con vencimiento: si el worker muere, la corrida queda fallida y se puede lanzar otra). Corre `jobs/actualizar_venta.py` en un subproceso (mismo python, `-I -X utf8`, mismo entorno), con tope de 30 min.
  - Horario (`APP_VENTA_HORAS`, por defecto 08:30, 09:00, 10:00): 08:30 automática; 09:00 y 10:00 son reintentos y solo corren si ninguna corrida del día terminó bien. Después queda el botón «Actualizar ventas» del admin (máximo uno cada 2 min).
  - Registro de corridas: tabla `corridas_venta` (inicio, fin, origen, quién, resultado, mensaje sin credenciales, venta cargada). `APP_TAREA_VENTA=0` apaga el horario interno.
  - `jobs/registrar_tarea_venta.ps1` queda solo como respaldo histórico: **no registrarlo** junto con la tarea interna.
- **Subida del pronóstico al DWH (14-12-2026, solo botón del admin, sin horario):** `jobs/subir_pronostico_dwh.py [--vista-previa]` (lógica en `backend/app/reparto/subida_dwh.py`; misma regla que la celda 8 de `tablero/new/actualizar_tablero_bottom.ipynb`). Versión vigente de `datos/publicado`; tiendas con código numérico y no ocultas (modelo + proyectadas con código; las N-xx sin código no); unidades = p/10 redondeadas (0.5 sube, negativos → 0), con ceros; rango = hoy (fecha local del servidor) → último día del pronóstico. Borra ese rango de `SIFRAH_DWH.dbo.FACT_UNIDADES_PROYECTADAS_DS` e inserta por lotes de 5000 en UNA transacción; después lee la tabla y compara filas y unidades por día. Se detiene sin escribir (código 2, `DETENIDO`) si un control no pasa (vacíos, nombres vacíos o de más de 150, llave repetida) o si la tabla tiene en el rango tiendas que no se vuelven a subir. Código 0 solo si la tabla coincide; la última línea es `RESUMEN_JSON {...}`. Corre como la venta (`backend/app/reparto/tarea_subida_dwh.py`: subproceso en Job Object, lease en `app.sqlite`, tabla `corridas_subida_dwh`, salida saneada, tope `APP_SUBIDA_DWH_TIMEOUT_MIN`, 30) y es excluyente con ella: mientras una corre, la otra no se lanza.
- **Cambios del admin en tiendas:** apertura, cierre, espejo, monto, tienda nueva, plantilla. Al guardar, el reparto se recalcula en el servidor y se publica una versión nueva. Sin pasos manuales.
- **Reglas de negocio:** las del tablero actual. No se inventa ninguna regla nueva.
  - Reparto por presupuesto: cuaderno `tablero/new/actualizar_tablero_niveles.ipynb`, celda 20.
  - Cierres: 0 desde el día siguiente al último día.
  - WAPE y sesgo: `docs/componentes/tablero_niveles.md` § «Regla del WAPE».
  - Decisión #97 para tiendas que el modelo cubre en parte.
- **Qué modelo muestra cada vista** (`app/datos/calculos.py`, `nivel_vista` / `pron_vista`): sin filtros de familia hacia abajo ni tienda = modelo de línea; con familia, subfamilia o personalidad = modelo de nodo; con tienda = suma de las series bottom. Los modelos de línea y nodo cubren hasta `niv.hasta`; después, y en las series sin modelo, la suma bottom.
  - **Solo suma bottom desde una fecha (decisión del 10-12-2026, CP-10):** en **Bisutería, desde el 10-12-2026**, todas las vistas y todos los niveles (línea, familia, subfamilia, personalidad, con o sin tienda; también desglose, detalle, semanas y métricas) muestran la suma de las series bottom (unidades = Σ p; soles = Σ ppu × p de cada serie). Antes del 10-12 y en las demás líneas, sin cambio; en «Todas» las demás líneas siguen con su modelo.
  - Parámetro: `SOLO_BOTTOM_DESDE` en `app/datos/almacen.py` (`{'BISUTERIA': '2026-12-10'}`), reemplazable con `APP_SOLO_BOTTOM_DESDE` (`LINEA=AAAA-MM-DD`, coma entre líneas, `-` = ninguna). `publicar.py` lo escribe en `meta.niv.solo_bottom_desde` de cada versión; al cargar manda el de la versión y, si no lo trae (versiones anteriores), el de la variable o el fijo.
  - **Carteras y mochilas desde el 11-12-2026 (decisión #106, 12-12-2026):** el pronóstico nuevo del bottom de la línea (corte 10-12) reemplaza al anterior desde el 11-12 (§ 4.1) y, desde esa fecha, todas las vistas y niveles de Carteras muestran la suma bottom.
  - **Complementos de vestir desde el 11-12-2026 (decisión #112, 14-12-2026):** igual que Carteras. Valor fijo: `{'BISUTERIA': '2026-12-10', 'CARTERAS Y MOCHILAS': '2026-12-11', 'COMPLEMENTOS DE VESTIR': '2026-12-11'}`.
  - Una línea de `solo_bottom_desde` que no está en el catálogo de líneas **detiene** la publicación (`publicar.py`) y la carga de la versión (`almacen.py`, `validar_solo_bottom`); antes se ignoraba en silencio.

## 2. Carpetas y dueños

| Carpeta | Dueño | Contenido |
|---|---|---|
| `backend/app/datos/`, `backend/app/api/vistas.py`, `backend/tests/datos/` | Ejecutor DATOS | Almacén en memoria, agregaciones, KPIs, métricas, caché de respuestas |
| `backend/app/reparto/`, `backend/app/api/admin.py`, `backend/jobs/`, `backend/tests/reparto/` | Ejecutor REPARTO | Motor de reparto, configuración de tiendas, tiendas nuevas del DWH, plantilla, tarea diaria |
| `backend/app/main.py`, `config.py`, `auth/`, `seguridad/`, `backend/tests/seguridad/`, `iis/`, `requirements.txt`, `.env.ejemplo` | Ejecutor SEGURIDAD | Entra ID, sesiones, roles, intentos, CSRF, cabeceras, caché HTTP, despliegue con varios procesos |
| `frontend/` | Ejecutor FRONTEND | React + Vite + TypeScript, ECharts, diseño de la plantilla actual |

`dashboard/datos/` es la carpeta de ejecución, ignorada en copias. La forma se define en § 4.

## 3. Interfaces Python

- **`app.seguridad.dependencias`** (SEGURIDAD):
  - `usuario_actual(request) -> Usuario(correo, nombre, rol)`: 401 si no hay sesión.
  - `requiere_admin`: 403 si el rol no es admin.
  - `verificar_csrf`: 403 si falta la cabecera `X-CSRF-Token` o no coincide. Se usa en todo POST, PUT o DELETE.
  - Los otros ejecutores, en sus pruebas, sobrescriben estas dependencias con `app.dependency_overrides`.
- **`app.api.vistas:router`** (DATOS) y **`app.api.admin:router`** (REPARTO) son `APIRouter` sin prefijo. `main.py` los monta bajo `/api`.
- **`app.datos.almacen`** (DATOS):
  - `obtener() -> Almacen`: singleton por proceso que lee la versión publicada.
  - `version_actual() -> str`.
  - Cada proceso recarga si cambió `datos/publicado/VERSION`. Así funciona con varios procesos detrás del balanceador.
- **`app.reparto.motor`** (REPARTO): `calcular(config_tiendas, base) -> series proyectadas (serie × día, unidades)`. La publicación (`app.reparto.publicar.publicar_version(...)`) escribe una versión nueva en `datos/publicado/` de forma atómica y actualiza `VERSION`.

## 4. Datos en disco (`dashboard/datos/`)

| Ruta | Qué | Quién escribe |
|---|---|---|
| `base/pronostico_base.npz` + `base/meta.json` | Extraído **una vez** del objeto `D` del HTML vigente: p, codes, cat, ppu, fp, niv, ocultas, fam_ocultas, tiendas, proy, cierres, etc. Script `backend/jobs/extraer_base.py` | REPARTO |
| `publicado/<version>/` | Pronóstico final (base + reparto + cierres), real diario u y S/, real semanal, stock si aplica, agregados precalculados. TK-FACTURA usa el par opcional `rf.npy` y `rfs.npy` con la forma y tipos de `r` y `rs` y MD5 en el manifiesto (sin el par, `real_factura` es `null`). | REPARTO (publica), DATOS (define el formato que lee, en `app/datos/formato.py`) |
| `publicado/VERSION` | Nombre de la versión vigente | REPARTO |
| `base/propia_extra.json` | Venta de los días que la forma «propia» del e-commerce necesita y `D.dr` no trae (01-02-2026, para el 31-01-2027). Script `backend/jobs/extraer_propia_extra.py` | REPARTO |
| `base/mapa_producto.csv` | Copia sin cambios de `tablero/new/mapa_producto.csv` (12-12-2026, MD5 30B436DA): cruce del producto del DWH con línea × familia × subfamilia × personalidad del modelo. La lee `app/reparto/dwh.py` (`APP_MAPA_PRODUCTO` la reemplaza) | REPARTO |
| `app.sqlite` | Tablas `tiendas_config` (con `codigo_dwh`), `cierres`, `cambios_admin`, `objetivos`, `venta_fuera` (REPARTO); `sesiones`, `intentos`, `bitacora` (SEGURIDAD). Modo WAL | ambos, tablas separadas |

### 4.1 Pronóstico nuevo de una línea: `jobs/cargar_pronostico_linea.py` (12-12-2026)

- **Uso:** `python -I -X utf8 jobs/cargar_pronostico_linea.py --linea "CARTERAS Y MOCHILAS" --parquet <archivo> --desde 2026-12-11 [--factor F --ventana-factor INICIO FIN] [--ppu-nodo "LÍNEA|FAMILIA|SUBFAMILIA|PERSONALIDAD=valor" …] [--sin-publicar]`. Sirve para cualquier línea (Accesorio de cabello, Complementos de vestir, actualización de Bisutería).
- **Entra:** el archivo «para el tablero» del cuaderno por línea (sección 28): `nivel` = bottom, `serie` = tienda\|línea\|familia\|subfamilia\|personalidad, `fecha`, `base` = unidades.
- **Regla (decisión #97, la de Bisutería en `extraer_base.py`; Carteras sin factor):** desde `--desde` y solo en los días que el archivo cubre (los demás se informan y quedan como estaban): tienda que el modelo pronostica → sus series de la línea = modelo (× factor en la ventana, × 10 y redondeo); serie de la línea de esa tienda que el modelo no trae → 0 (sin familias ocultas); tienda que el modelo no cubre → sin cambio; cierres que vienen en la base → 0 desde el día siguiente al último día.
- **Dónde se aplica:** en `datos/base/`: `pronostico_base.npz` (tiendas del modelo bottom del tablero), `modelo_proyectadas.parquet` (tiendas proyectadas: el motor aplica la misma regla al recalcular, con la fecha de `meta.reparto.modelos_linea[línea]`) y `meta.json` (`reparto.modelos_linea`: desde, factor, ventana, días, archivo y MD5). Cada publicación (admin o este job) arma la versión desde la base, así que el cambio queda en todas las versiones siguientes; la tarea diaria copia el pronóstico de la versión vigente y solo cambia el real: no lo pisa. El servicio vuelve a leer la base si cambian sus archivos (`servicio.base()`).
- **Controles (detienen sin escribir):** línea única y presente en el catálogo, sin vacíos ni negativos, sin serie y día repetidos, `--desde` dentro del horizonte; nodo nuevo sin PPU en la base y sin `--ppu-nodo` aprobado; nodo nuevo que solo traen tiendas proyectadas; tienda del modelo que el catálogo no tiene; otras líneas, días anteriores y tiendas no cubiertas sin cambio; totales por día antes y después (base y versión publicada).
- **Series que el dashboard no tiene (decisión #108, «todo lo que pronostica el modelo entra»; antes se excluían con un tope de 2 %):** se agregan. Tienda del modelo → fila nueva al final de `pronostico_base.npz` (`codes`, `p` del modelo, `r`/`rs`/`rw`/`rws` = 0, sin stock) y, si la familia, subfamilia o personalidad no está en `meta.cat`, se agrega al final de su lista (los códigos existentes no cambian); proyectada → la agrega el motor al recalcular (`motor._regla_97` y `armar_pronostico`). PPU de la serie nueva = PPU del nodo en la cadena que ya tiene la base (la misma regla de `motor.armar_pronostico` y de la tarea diaria); nodo sin PPU en la base → solo con `--ppu-nodo` (valor aprobado), si no se detiene. Quedan en `meta.reparto.modelos_linea[línea].series_agregadas` (series y PPU de nodos nuevos, acumulados entre corridas) y el job informa series, tiendas, unidades y S/ agregados por nodo. La tarea diaria carga la venta real en esas series cuando `mapa_producto.csv` lleva el producto a ese nodo (si el mapa lo lleva a otro nodo, la venta va a ese otro). `/api/catalogo` y la descarga HTML las muestran porque salen de las series de la versión.
- **Idempotente:** correrlo dos veces con el mismo archivo deja la misma base. La publicación pasa por el candado de `publicar.py`. Requiere `app.sqlite` con la configuración de tiendas (`jobs/inicializar_config.py`).
- **Carteras y mochilas (12-12-2026):** archivo `checkpoints/CP-14_lineas_bottom/salidas/carteras_y_mochilas/pronostico_tablero_bottom_carteras_y_mochilas_20261210.parquet`, desde el 11-12-2026 hasta el 31-01-2027 (el archivo cubre todo el horizonte), sin factor.

**Formato de `publicado/<version>/`:** lo fija DATOS en `app/datos/formato.py` en su primera hora de trabajo, y REPARTO lo usa. Mientras tanto, REPARTO entrega su salida como DataFrame en memoria y prueba con su propio adaptador.

### 4.2. Ajustes manuales del pronóstico

Desde `backend`, ejecutar `python jobs/ajustes_manuales.py --agregar --tiendas 007 --factor 0.5 --desde 2026-12-01 --hasta 2026-12-31 --motivo Piura`. Se admiten varios códigos separados por espacios, o `--lineas ROPA --factor 0` con las mismas fechas y un motivo. Los filtros se intersectan y omitir uno incluye todos sus valores. `--listar` muestra los ID y `--quitar ID` elimina una regla. `--datos RUTA` selecciona la carpeta completa, incluido su SQLite.

Con `--lineas BELLEZA --familias BLENDER BROCHAS ESPEJO "PORTA COSMETICOS"`, cada familia debe existir en el catálogo y en al menos una de las líneas elegidas. Con filtro de familias y factor cero, 6d descuenta solo lo quitado sin anular los modelos completos de línea y nodo.

El job guarda las reglas bajo candado en `base/meta.json`, en `reparto.ajustes_manuales`. Repetir filtros, fechas y factor conserva el ID y el motivo original. Al agregar o quitar, informa unidades y soles visibles por mes y publica salvo con `--sin-publicar`, que guarda para la siguiente publicación. Requiere configuración de tiendas.

Cada armado aplica las reglas en orden de alta sobre las décimas enteras después del reparto, #97 y cierres, con ambos extremos incluidos y redondeo al par por regla. Incluye proyectadas y respeta la ventana ya cargada de cada línea. 6d descuenta la diferencia del universo hasta `niv.hasta`, con mínimo cero. Un factor cero para toda una línea anula también sus modelos de línea y nodo. Las recargas conservan las reglas.

## 5. API HTTP (JSON; fechas ISO; montos sin redondear, el frontend formatea)

| Método y ruta | Rol | Respuesta |
|---|---|---|
| GET `/api/auth/login` | — | Redirige a Entra |
| POST `/api/auth/callback` | — | form_post de Entra; crea la sesión; redirige a `/` |
| POST `/api/auth/logout` | usuario | Cierra la sesión (con CSRF) |
| GET `/api/yo` | usuario | `{correo, nombre, rol, csrf}` |
| GET `/api/estado` | usuario | `{ultimo_pronostico, venta_hasta, actualizado_en, version}` |
| GET `/api/catalogo` | usuario | `{tiendas:[{codigo,nombre}], lineas, familias, subfamilias, personalidades, meses}` (sin ocultas) |
| GET `/api/pronostico?mes=&moneda=u\|s&tienda=&linea=&familia=&subfamilia=&personalidad=` | usuario | `{kpis, semanal:[{semana,real,pron,ly}], diario:[{fecha,real,pron,ly,wape}], desglose, detalle_tienda}`. Mismas cifras que el HTML actual con los mismos filtros |
| GET `/api/metricas?mes=&moneda=` | usuario | `{cadena:{wape,sesgo}, lineas:[{linea,wape,sesgo}]}` según la regla del tablero |
| GET `/api/tiendas` | usuario | `{pronosticadas:[…], no_entran:[{tienda,motivo}], proyectadas:[…], cierres:[…]}` |
| GET `/api/resumen?mes=` | usuario | `{proyectadas:[…], semanal:[…]}` |
| GET `/api/admin/tiendas` | admin | `{proyectadas:[config], nuevas_detectadas:[…], asignables_dwh:[…], elegibles_espejo:[…], cierres:[cierre], meses, objetivos, venta_sin_asignar:[…]}` (§ 5.1) |
| PUT `/api/admin/tiendas/{codigo}` | admin + CSRF | `{espejo, montos:{mes:monto}, apertura, cierre, codigo_dwh}` (todos opcionales) → valida, recalcula y publica; `{version, mensaje}` |
| POST `/api/admin/tiendas` | admin + CSRF | Tienda nueva → `{version, mensaje}` |
| GET `/api/admin/cierres` | admin | `{cierres:[cierre]}` (§ 5.1) |
| POST `/api/admin/cierres` | admin + CSRF | `{codigo, ultimo_dia}` para cualquier tienda → `{version, mensaje}` |
| DELETE `/api/admin/cierres/{codigo}` | admin + CSRF | Anula un cierre programado (`anulable: true`) → `{version, mensaje}`; si no se puede, 400 con el motivo |
| GET `/api/admin/plantilla` | admin | Descarga del estado actual de tiendas (hoja «Tiendas») y objetivos de la cadena (hoja «Objetivos») (xlsx) |
| POST `/api/admin/plantilla` | admin + CSRF | Sube la plantilla (las dos hojas): primero valida y devuelve la vista previa `{errores, cambios, mensaje}`; aplica con `?confirmar=1` (`{…, version, mensaje}`) |
| GET `/api/admin/cambios` | admin | Bitácora `{cambios:[{fecha, usuario, accion, detalle, cambios:[cambio], version}]}` |

- **Caché:** toda respuesta GET de datos lleva `ETag` = versión + hash de los parámetros y `Cache-Control: private, max-age=300, must-revalidate`.
  - Si llega `If-None-Match` igual, la respuesta es 304.
  - Además, cada proceso guarda en una LRU las respuestas por clave (versión, ruta, parámetros normalizados).
- **Errores:** `{detalle}` en español corto, sin trazas.

### 5.1 Admin: formas (REPARTO, 11-12-2026)

- **`config`** (proyectadas): `{codigo, nombre, espejo, montos:{mes:monto}, apertura, cierre, codigo_dwh}`. `codigo_dwh` (texto o `null`): código real del DWH de una tienda con código provisional (N06, N07, N09, N10…); su venta se carga como venta de la N-xx y ese código ya no aparece como «nueva detectada». Solo para códigos provisionales; no puede ser una tienda del pronóstico ni estar asignado a otra.
- **`nuevas_detectadas`**: `[{codigo, nombre, primera_venta, sugerida}]`. `sugerida` = código de la N-xx que coincide por nombre (o `null`): el frontend ofrece «Asignar a N-xx» (PUT `/api/admin/tiendas/{N-xx}` con `{codigo_dwh: codigo}`) en vez de crear otra tienda. **`asignables_dwh`**: `[{codigo, nombre}]` = N-xx sin código del DWH.
- **`cierre`**: `{codigo, tienda, ultimo_dia (ISO), nota, programado, anulable, motivo_no_anulable}`. `programado` = el último día es hoy o después. Se anula si está programado y no viene ya en el pronóstico (los de 66 y 95 al 31-12-2026 vienen en el pronóstico: `anulable: false`).
- **`objetivos`**: `{mes: objetivo de la cadena}` vigente (el del tablero con las correcciones de la plantilla). Afecta la participación de cada tienda (presupuesto ÷ objetivo); el reparto usa el monto de la tienda tal cual.
- **`venta_sin_asignar`**: venta del DWH que la tarea diaria no pudo cargar, `[{tienda_codigo, tienda_nombre, motivo, unidades, soles, desde, hasta}]`; `motivo` ∈ «Tienda sin configurar», «Producto sin serie en el pronóstico». Al asignar el código del DWH (o configurar la tienda), esa venta se incorpora en la siguiente actualización diaria y sale de la lista. Lista vacía = no hay venta fuera.
- **`cambio`** (vista previa e historial): `{tienda_codigo, tienda_nombre, campo, tipo, antes, despues}`.
  - `tienda_codigo`: «004» (numérico con 3 dígitos) o «N09»; `null` en el objetivo de la cadena.
  - `campo` (rótulo para mostrar): «Nombre», «Apertura», «Cierre», «Tienda espejo», «Monto diciembre 2026», «Código del DWH», «Objetivo de la cadena diciembre 2026».
  - `tipo` ∈ `fecha` (ISO aaaa-mm-dd), `monto` (S/, número sin redondear), `tienda` (código), `texto`. `antes`/`despues` crudos; `null` = sin valor.
- **Vista previa de la plantilla**: `errores` = textos listos para mostrar («Fila 16 · N09 Real Plaza Sullana: la apertura no es una fecha válida (dd-mm-aaaa); el monto de diciembre 2026 no es un número; la tienda espejo 999 no existe.»); `mensaje` = resumen (con errores: «La plantilla tiene N filas con errores; corrígelas y vuelve a subirla.»; sin cambios: «La plantilla no trae cambios.»; si hay cambios válidos: `null`). Nunca trae a la vez errores y «no trae cambios».
- **Guardado**: `mensaje` = «Cambios guardados y publicados.» (sin el ID de versión; `version` queda para uso interno).
- **Venta real** (`GET /api/admin/venta`, `POST /api/admin/venta` con CSRF): estado `{en_curso, ultima, venta_hasta, version, espera_seg, horas, horario_activo}`; cada corrida `{id, origen, quien, turno, inicio, fin, resultado, mensaje, detalle, venta_hasta}` con `origen` ∈ automatica, reintento, boton y `resultado` ∈ en_curso, ok, falla. El POST lanza la actualización (200 con el estado), 409 si ya hay una en curso (automática o de otro admin), 429 antes de 2 min desde el último lanzamiento del botón. `mensaje` y `detalle` van sin credenciales, cadenas de conexión ni rutas. Cada lanzamiento queda en la bitácora (`actualizar_venta`, correo del admin).
- **Subir pronóstico al DWH** (`GET /api/admin/subida-dwh`, `POST /api/admin/subida-dwh` con CSRF; solo admin): estado `{en_curso, ultima, version, espera_seg, vista_previa}`. `vista_previa` se calcula en el servidor sin tocar la base: `{version, desde, hasta, dias, tiendas, filas, unidades, por_linea: [{linea, unidades}], familias_ocultas}` o `{version, error}` (el botón queda deshabilitado). Cada corrida `{id, origen, quien, inicio, fin, resultado, mensaje, detalle, resumen}`; `resumen` = `{desde, hasta, tiendas, filas, unidades, borradas, insertadas, coincide, tiendas_fuera, tiendas_nuevas, version}` o null. El POST lanza la subida (200 con el estado), 409 si ya hay una subida en curso o corre la actualización de la venta (y el POST de la venta da 409 mientras corre una subida), 429 antes de 2 min desde el último lanzamiento. Bitácora: `subir_pronostico_dwh`, correo del admin.
- **Plantilla**: códigos de tienda y espejo como texto («004»); fechas como texto dd-mm-aaaa (se aceptan también aaaa-mm-dd y fechas de Excel); columna opcional `codigo_dwh`. Límites: 1 MB subido, 5 MB descomprimido, 2.000 filas, 60 columnas; se rechazan fórmulas y textos que empiezan con =, +, -, @, tab, CR o salto de línea (salvo números con signo) y montos negativos, no numéricos o mayores que 1e9.

## 6. Textos visibles

- Español sin errores, sin texto redundante y minimalista.
- Sin nombres de personas, IDs internos, «supuesto», «HIPÓTESIS» ni rutas.
- La fecha de control se muestra seca: «Último pronóstico: 10-12-2026». Nunca se explica por qué es esa fecha.
- Términos técnicos sin traducir (WAPE).
