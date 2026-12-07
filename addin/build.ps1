# Baut das Add-in mit dem Roslyn-Compiler der Visual Studio Build Tools (kein .NET SDK und kein MSBuild-Projekt nötig).
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSCommandPath
$csc = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\BuildTools\MSBuild\Current\Bin\Roslyn\csc.exe"
if (-not (Test-Path $csc)) { throw "csc.exe nicht gefunden: $csc (Visual Studio Build Tools 2022 installieren)" }
$sw = "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist"
$lib = Join-Path $here 'lib'
$bin = Join-Path $here 'bin'
New-Item -ItemType Directory $bin -Force | Out-Null

$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$refs = @(
    "$sw\SolidWorks.Interop.sldworks.dll",
    "$sw\SolidWorks.Interop.swconst.dll",
    "$sw\SolidWorks.Interop.swpublished.dll",
    "$lib\Microsoft.Web.WebView2.Core.dll",
    "$lib\Microsoft.Web.WebView2.WinForms.dll",
    "$fw\System.Windows.Forms.dll",
    "$fw\System.Drawing.dll"
) | ForEach-Object { "/reference:$_" }

& $csc /nologo /target:library /platform:x64 /optimize+ /debug:pdbonly /out:"$bin\SwChatAddin.dll" @refs `
    "$here\AddIn.cs" "$here\ChatControl.cs"
if ($LASTEXITCODE -ne 0) { throw "Kompilierung fehlgeschlagen (Exit $LASTEXITCODE)" }

Copy-Item "$lib\Microsoft.Web.WebView2.Core.dll", "$lib\Microsoft.Web.WebView2.WinForms.dll", "$lib\WebView2Loader.dll" $bin -Force
# Die SolidWorks-Interop-Assemblies (Ordner "redist", zum Mitliefern gedacht) müssen neben dem Add-in liegen, sonst findet
# sie weder RegAsm noch die .NET-Laufzeit in SolidWorks.
Copy-Item "$sw\SolidWorks.Interop.sldworks.dll", "$sw\SolidWorks.Interop.swconst.dll", "$sw\SolidWorks.Interop.swpublished.dll" $bin -Force
$native = Join-Path $bin 'runtimes\win-x64\native'
New-Item -ItemType Directory $native -Force | Out-Null
Copy-Item "$lib\WebView2Loader.dll" $native -Force
Write-Host "Fertig: $bin\SwChatAddin.dll"
