<#
  Inicia (o reinicia sin cortar sesiones) el dashboard en IIS y comprueba /salud. Correr como administrador:
      .\iniciar.ps1 -Sitio DashboardPronostico [-Reciclar]
  -Reciclar: reciclaje solapado del grupo de aplicaciones (p. ej. tras cambiar el .env o actualizar el código).
  Las sesiones viven en datos\app.sqlite: nadie tiene que volver a ingresar.
#>
param(
    [string]$Sitio = 'DashboardPronostico',
    [switch]$Reciclar,
    [string]$UrlSalud = ''
)
$ErrorActionPreference = 'Stop'
Import-Module WebAdministration

$grupo = (Get-Item "IIS:\Sites\$Sitio").applicationPool
if ((Get-WebAppPoolState -Name $grupo).Value -ne 'Started') { Start-WebAppPool -Name $grupo }
elseif ($Reciclar) { Restart-WebAppPool -Name $grupo }
if ((Get-WebsiteState -Name $Sitio).Value -ne 'Started') { Start-Website -Name $Sitio }

if (-not $UrlSalud) {
    $enlace = Get-WebBinding -Name $Sitio | Select-Object -First 1
    $partes = $enlace.bindingInformation.Split(':')
    $servidor = if ($partes[2]) { $partes[2] } else { 'localhost' }
    $UrlSalud = "$($enlace.protocol)://${servidor}:$($partes[1])/salud"
}
for ($i = 0; $i -lt 30; $i++) {
    try {
        $r = Invoke-WebRequest -Uri $UrlSalud -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -eq 200) { Write-Host "OK: $UrlSalud responde."; exit 0 }
    } catch { Start-Sleep -Seconds 2 }
}
Write-Error "No responde $UrlSalud. Revise datos\registros\uvicorn*.log."
