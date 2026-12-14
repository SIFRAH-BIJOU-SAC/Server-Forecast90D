<#
  Instala el dashboard en IIS (Windows Server). Correr como administrador desde la carpeta dashboard\iis:
      .\instalar.ps1 -Sitio DashboardPronostico -HostName pronostico.sifrah.com -CertThumbprint <huella>
  Requisitos previos (los instala TI): IIS, HttpPlatformHandler 1.2, Python 3.14 en el PATH (py -3.14),
  URL Rewrite (obligatorio: sin él el instalador se detiene antes de cambiar nada).
  Además, TI debe activar el Smart Lockout de Entra ID con umbral 5 (ver LEEME_instalacion.md).
  Qué hace:
    1. .venv en dashboard\ e instala requirements.txt
    2. .env desde .env.ejemplo si no existe (luego hay que llenarlo)
    3. carpetas datos\ y datos\registros con permiso de escritura para el grupo de aplicaciones
    4. iis\sitio\web.config desde la plantilla (ruta real, regla de IP real de URL Rewrite y APP_IP_REAL_IIS=1)
    5. grupo de aplicaciones sin código administrado, siempre encendido, sin reciclaje periódico y con
       reciclaje solapado (el proceso nuevo arranca antes de cerrar el viejo; las sesiones están en la base)
    6. sitio con enlace HTTPS (si se da la huella del certificado)
#>
param(
    [string]$Sitio = 'DashboardPronostico',
    [string]$HostName = '',
    [string]$CertThumbprint = '',
    [int]$PuertoHttps = 443
)
$ErrorActionPreference = 'Stop'
Import-Module WebAdministration

$iis = $PSScriptRoot
$dashboard = (Resolve-Path (Join-Path $iis '..')).Path
$grupo = $Sitio

# 0. requisito: URL Rewrite (la app solo conoce la IP real si IIS reemplaza X-Forwarded-For con la IP de la conexión)
if (-not (Test-Path "$env:SystemRoot\System32\inetsrv\rewrite.dll")) {
    throw 'Falta el módulo URL Rewrite de IIS. Instálelo y vuelva a correr instalar.ps1 (no se cambió nada).'
}

# 1. entorno de Python
if (-not (Test-Path "$dashboard\.venv\Scripts\python.exe")) { py -3.14 -m venv "$dashboard\.venv" }
& "$dashboard\.venv\Scripts\python.exe" -m pip install --upgrade pip
& "$dashboard\.venv\Scripts\python.exe" -m pip install -r "$dashboard\requirements.txt"

# 2. .env
if (-not (Test-Path "$dashboard\.env")) {
    Copy-Item "$dashboard\.env.ejemplo" "$dashboard\.env"
    Write-Warning "Se creó $dashboard\.env desde el ejemplo: complételo (Entra ID, APP_ADMINS, SQL) antes de usar el sitio."
}

# 3. carpetas de datos
New-Item -ItemType Directory -Force "$dashboard\datos\registros" | Out-Null

# 4. web.config del sitio
$sitioDir = Join-Path $iis 'sitio'
New-Item -ItemType Directory -Force $sitioDir | Out-Null
$xml = (Get-Content (Join-Path $iis 'web.config') -Raw -Encoding UTF8).Replace('RUTA_DASHBOARD', $dashboard)
$regla = '<rewrite><rules><rule name="IpReal" stopProcessing="false"><match url=".*" />' +
         '<serverVariables><set name="HTTP_X_FORWARDED_FOR" value="{REMOTE_ADDR}" /></serverVariables>' +
         '<action type="None" /></rule></rules></rewrite>'
$xml = $xml.Replace('<!--REGLA_IP-->', $regla)
$xml = $xml.Replace('<!--MARCA_IP-->', '<environmentVariable name="APP_IP_REAL_IIS" value="1" />')
# permite que la regla escriba la variable (si ya estaba permitida, appcmd avisa del duplicado y se sigue)
& "$env:SystemRoot\System32\inetsrv\appcmd.exe" set config -section:system.webServer/rewrite/allowedServerVariables /+"[name='HTTP_X_FORWARDED_FOR']" /commit:apphost 2>$null | Out-Null
$permitidas = (& "$env:SystemRoot\System32\inetsrv\appcmd.exe" list config -section:system.webServer/rewrite/allowedServerVariables) -join "`n"
if ($permitidas -notmatch 'HTTP_X_FORWARDED_FOR') {
    throw 'No se pudo permitir HTTP_X_FORWARDED_FOR en URL Rewrite (appcmd). Sin eso la app no conoce la IP real.'
}
Set-Content -Path (Join-Path $sitioDir 'web.config') -Value $xml -Encoding UTF8

# 5. grupo de aplicaciones
if (-not (Test-Path "IIS:\AppPools\$grupo")) { New-WebAppPool -Name $grupo | Out-Null }
$ruta = "IIS:\AppPools\$grupo"
Set-ItemProperty $ruta -Name managedRuntimeVersion -Value ''
Set-ItemProperty $ruta -Name startMode -Value 'AlwaysRunning'
Set-ItemProperty $ruta -Name processModel.idleTimeout -Value ([TimeSpan]::Zero)
Set-ItemProperty $ruta -Name recycling.periodicRestart.time -Value ([TimeSpan]::Zero)
Set-ItemProperty $ruta -Name recycling.disallowOverlappingRotation -Value $false

# permisos: lectura del proyecto, escritura solo en datos\
$cuenta = "IIS AppPool\$grupo"
icacls $dashboard /grant "${cuenta}:(OI)(CI)RX" /T /Q | Out-Null
icacls "$dashboard\datos" /grant "${cuenta}:(OI)(CI)M" /T /Q | Out-Null

# 6. sitio
if (-not (Test-Path "IIS:\Sites\$Sitio")) {
    New-Website -Name $Sitio -PhysicalPath $sitioDir -ApplicationPool $grupo -Port 8080 -HostHeader $HostName | Out-Null
} else {
    Set-ItemProperty "IIS:\Sites\$Sitio" -Name physicalPath -Value $sitioDir
}
Set-ItemProperty "IIS:\Sites\$Sitio" -Name applicationDefaults.preloadEnabled -Value $true
if ($CertThumbprint) {
    if (-not (Get-WebBinding -Name $Sitio -Protocol https)) {
        New-WebBinding -Name $Sitio -Protocol https -Port $PuertoHttps -HostHeader $HostName -SslFlags 1
    }
    (Get-WebBinding -Name $Sitio -Protocol https).AddSslCertificate($CertThumbprint, 'My')
    Get-WebBinding -Name $Sitio -Protocol http | Remove-WebBinding
} else {
    Write-Warning 'Sin certificado: el sitio queda en http://:8080 solo para pruebas. Con APP_HTTPS=1 las cookies exigen HTTPS.'
}
Write-Host "Listo. Después de completar el .env: .\iniciar.ps1 -Sitio $Sitio"
