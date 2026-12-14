# Registra la tarea diaria de las 08:30 (venta real del dashboard) en el Programador de tareas de Windows.
# Uso (PowerShell como administrador): .\registrar_tarea_venta.ps1 -Python "C:\ruta\venv\Scripts\python.exe"
param(
    [Parameter(Mandatory = $true)][string]$Python,
    [string]$Hora = "08:30",
    [string]$Nombre = "Dashboard pronostico - venta real"
)
$ErrorActionPreference = "Stop"
$carpeta = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $carpeta "actualizar_venta.py"
if (-not (Test-Path $Python)) { throw "No existe $Python" }
if (-not (Test-Path $script)) { throw "No existe $script" }
$accion = New-ScheduledTaskAction -Execute $Python -Argument "-I -X utf8 `"$script`"" -WorkingDirectory $carpeta
$disparador = New-ScheduledTaskTrigger -Daily -At $Hora
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName $Nombre -Action $accion -Trigger $disparador -Settings $ajustes `
    -Description "Trae la venta real del DWH y publica una version nueva del dashboard" -Force | Out-Null
Write-Host "Tarea '$Nombre' registrada a las $Hora"
