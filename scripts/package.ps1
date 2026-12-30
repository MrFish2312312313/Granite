# Make dist\Granite-Setup-VERSION.exe from the engines, the Python runtime and the app.
#   -Bin      folder with granite-engine-sm89.exe, granite-engine-sm120.exe and the two cuBLAS DLLs (build-engine.ps1)
#   -Runtime  the embeddable Python 3.13 with engine\requirements.txt installed (docs\building.md)
param(
    [string]$Tools = $(if ($env:GRANITE_TOOLS) { $env:GRANITE_TOOLS } else { "C:\GraniteBuild" }),
    [string]$Bin = "$Tools\out",
    [string]$Runtime = "$Tools\runtime",
    [string]$OutDir = "",
    [switch]$StageOnly
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $root "dist" }
$version = [regex]::Match([IO.File]::ReadAllText("$root\granite\__init__.py"), '__version__ = "(.+?)"').Groups[1].Value
$stage = "$Tools\stage"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force "$stage\engine\bin", "$stage\engine\tools", $OutDir | Out-Null

function Copy-Tree($from, $to, [string[]]$skip = @()) {
    robocopy $from $to /E /NJH /NJS /NDL /NFL /NP /XD __pycache__ @skip | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "copy failed: $from" }
}
Copy-Tree "$root\granite" "$stage\granite"
Copy-Tree "$root\ui" "$stage\ui"
Copy-Tree $Runtime "$stage\runtime"
Copy-Tree "$root\engine\serve" "$stage\engine\serve" "$root\engine\serve\tests"
Copy-Tree "$root\engine\data" "$stage\engine\data" "$root\engine\data\bench"
Copy-Item "$root\engine\tools\*.py" "$stage\engine\tools"
Copy-Item "$root\engine\LICENSE", "$root\engine\THIRD_PARTY_LICENSES", "$root\engine\requirements.txt" "$stage\engine"
Copy-Item "$root\LICENSE", "$root\NOTICE", "$root\assets\granite.ico" $stage
foreach ($f in "granite-engine-sm89.exe", "granite-engine-sm120.exe", "cublas64_13.dll", "cublasLt64_13.dll") { Copy-Item "$Bin\$f" "$stage\engine\bin" }
if (-not (Test-Path "$Bin\Granite.exe")) { throw "Granite.exe is missing: run scripts\build-launcher.ps1" }
Copy-Item "$Bin\Granite.exe" $stage
"{0:n0} MB staged" -f ((Get-ChildItem -Recurse $stage | Measure-Object Length -Sum).Sum / 1MB)
if ($StageOnly) { return }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe", "$env:ProgramFiles\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 7 was not found." }
& $iscc /Qp "/DVersion=$version" "/DStage=$stage" "/DOut=$OutDir" "$root\installer\windows\granite.iss"
if ($LASTEXITCODE -ne 0) { throw "the setup did not compile" }
Get-ChildItem "$OutDir\Granite-Setup-$version.exe" | Select-Object Name, @{ n = "MB"; e = { [math]::Round($_.Length / 1MB) } }
