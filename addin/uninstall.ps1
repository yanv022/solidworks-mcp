# Entfernt das Add-in wieder aus SolidWorks (Administratorrechte nötig; SolidWorks vorher schließen).
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSCommandPath
$log = Join-Path $env:TEMP 'swchat-uninstall.log'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"")
    if (Test-Path $log) { Get-Content $log -Tail 8 }
    exit
}
Start-Transcript -Path $log -Force | Out-Null
try {
    $dll = Join-Path $here 'bin\SwChatAddin.dll'
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\RegAsm.exe" /unregister $dll
    Write-Host 'DEINSTALLATION OK.'
} catch {
    Write-Host "FEHLER: $_"
} finally {
    Stop-Transcript | Out-Null
    Start-Sleep -Seconds 3
}
