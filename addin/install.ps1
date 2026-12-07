# Registriert das Add-in in SolidWorks (braucht einmalig Administratorrechte; das Skript fragt selbst danach).
# Danach SolidWorks neu starten: Der Tab "KI-Assistent" erscheint im Task Pane rechts.
param([string]$ConfigDir = '')
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSCommandPath
$project = Split-Path -Parent $here
$log = Join-Path $env:TEMP 'swchat-install.log'

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    # Konfigurationsordner des aktuellen Benutzers merken und erhöht neu starten
    $cfg = Join-Path $env:LOCALAPPDATA 'SwChat'
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-ConfigDir', "`"$cfg`"")
    if (Test-Path $log) { Get-Content $log -Tail 12 }
    exit
}

Start-Transcript -Path $log -Force | Out-Null
try {
    $dll = Join-Path $here 'bin\SwChatAddin.dll'
    if (-not (Test-Path $dll)) { & (Join-Path $here 'build.ps1') }
    $regasm = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\RegAsm.exe"
    & $regasm /codebase $dll
    if ($LASTEXITCODE -ne 0) { throw "RegAsm Exit $LASTEXITCODE" }

    if ($ConfigDir) {
        New-Item -ItemType Directory $ConfigDir -Force | Out-Null
        $uvPath = (Get-Command uv -ErrorAction SilentlyContinue).Source
        if (-not $uvPath) { $uvPath = Join-Path (Split-Path $ConfigDir -Parent) 'Microsoft\WinGet\Links\uv.exe' }
        $conf = Join-Path $ConfigDir 'config.txt'
        if (-not (Test-Path $conf)) {
            "url=http://127.0.0.1:8000`r`nproject=$project`r`nuv=$uvPath" | Set-Content $conf -Encoding ASCII
        }
        Write-Host "Konfiguration: $conf"
    }
    Write-Host 'INSTALLATION OK. SolidWorks neu starten.'
} catch {
    Write-Host "FEHLER: $_"
} finally {
    Stop-Transcript | Out-Null
    Start-Sleep -Seconds 3
}
