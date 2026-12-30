# Build Granite.exe, the windowless starter: scripts\build-launcher.ps1
param(
    [string]$Tools = $(if ($env:GRANITE_TOOLS) { $env:GRANITE_TOOLS } else { "C:\GraniteBuild" }),
    [string]$OutDir = "$Tools\out"
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "toolchain.ps1")
$root = Split-Path -Parent $PSScriptRoot
$work = "$Tools\launcher"
New-Item -ItemType Directory -Force $work, $OutDir | Out-Null
Copy-Item "$root\installer\windows\launcher.*", "$root\assets\granite.ico" $work
Push-Location $work
try {
    rc /nologo launcher.rc
    if ($LASTEXITCODE -ne 0) { throw "rc failed" }
    cl /nologo /O2 /W4 /MT /utf-8 launcher.c launcher.res "/Fe:$OutDir\Granite.exe" /link /SUBSYSTEM:WINDOWS user32.lib
    if ($LASTEXITCODE -ne 0) { throw "cl failed" }
} finally { Pop-Location }
