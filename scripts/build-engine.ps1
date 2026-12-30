# Build the Windows engine for one GPU generation:  scripts\build-engine.ps1 -Arch 89|120
#
# Tools (docs\building.md): Visual Studio 2022 or newer with the C++ workload, and a tools folder holding venv\ (the
# CUDA 13.5 pip packages, cmake, ninja) and, when no Windows SDK is installed, sdk\ (its NuGet packages, unpacked).
param(
    [Parameter(Mandatory)][ValidateSet("89", "120")][string]$Arch,
    [string]$Tools = $(if ($env:GRANITE_TOOLS) { $env:GRANITE_TOOLS } else { "C:\GraniteBuild" }),
    [string]$OutDir = "",
    [string]$Models = "qwen4exp;qwen35;mistral5;museglimmer",
    [int]$Jobs = [math]::Max(2, [int]([Environment]::ProcessorCount / 2)),
    [switch]$ConfigureOnly
)
$ErrorActionPreference = "Stop"
(Get-Process -Id $PID).PriorityClass = "BelowNormal"      # the compilers inherit it, so the desktop stays responsive
$src = Join-Path (Split-Path -Parent $PSScriptRoot) $(if ($Arch -eq "120") { "engine-rtx50" } else { "engine" })
if (-not $OutDir) { $OutDir = Join-Path $src "bin" }
. (Join-Path $PSScriptRoot "toolchain.ps1")

# The pip package carries the cuBLAS DLLs without import libraries: make them from the DLLs' export tables.
foreach ($name in "cublas", "cublasLt") {
    $lib = "$cuda\lib\x64\$name.lib"
    if (Test-Path $lib) { continue }
    $def = "$cuda\lib\x64\$name.def"
    $names = & dumpbin /nologo /exports "$cuda\bin\x86_64\${name}64_13.dll" |
        ForEach-Object { if ($_ -match '^\s+\d+\s+[0-9A-F]+\s+[0-9A-F]{8}\s+(\S+)') { "    " + $Matches[1] } }
    if (-not $names) { throw "no exports found in ${name}64_13.dll" }
    [IO.File]::WriteAllLines($def, @("LIBRARY ${name}64_13.dll", "EXPORTS") + $names)
    & lib /nologo /machine:x64 "/def:$def" "/out:$lib" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "could not make $name.lib" }
}

$build = Join-Path $Tools "build-sm$Arch"
$f = { param($p) $p -replace '\\', '/' }
$flags = "--use-local-env"
& "$scripts\cmake.exe" -S (& $f $src) -B (& $f $build) -G Ninja "-DCMAKE_BUILD_TYPE=Release" "-DCMAKE_CUDA_ARCHITECTURES=$Arch" `
    "-DBASALT_MODELS=$Models" "-DBASALT_PYTHON_ENV=OFF" "-DCMAKE_C_COMPILER=cl" "-DCMAKE_CXX_COMPILER=cl" "-DCMAKE_CUDA_COMPILER=$(& $f "$cuda\bin\nvcc.exe")" `
    "-DCUDAToolkit_ROOT=$(& $f $cuda)" "-DCMAKE_CUDA_FLAGS=$flags" "-DCMAKE_MAKE_PROGRAM=$(& $f "$scripts\ninja.exe")" `
    "-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded"
if ($LASTEXITCODE -ne 0) { throw "configure failed" }
if ($ConfigureOnly) { return }
& "$scripts\cmake.exe" --build $build --target basalt -j $Jobs
if ($LASTEXITCODE -ne 0) { throw "build failed" }

New-Item -ItemType Directory -Force $OutDir | Out-Null
Move-Item -Force "$src\bin\basalt.exe" "$OutDir\granite-engine-sm$Arch.exe"
Copy-Item "$cuda\bin\x86_64\cublas64_13.dll", "$cuda\bin\x86_64\cublasLt64_13.dll" $OutDir
Get-ChildItem $OutDir | Select-Object Name, @{ n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
