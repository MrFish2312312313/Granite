# Dot-sourced by the build scripts: puts MSVC, a Windows SDK and the CUDA packages under $Tools on the environment.
$cuda = Join-Path $Tools "venv\Lib\site-packages\nvidia\cu13"
$scripts = Join-Path $Tools "venv\Scripts"
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw "Visual Studio with the C++ workload was not found." }
$msvc = (Get-ChildItem "$vs\VC\Tools\MSVC" | Sort-Object Name | Select-Object -Last 1).FullName

# The environment is set here rather than by vcvars64.bat, which fails when the SDK comes from NuGet.
$kits = (Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows Kits\Installed Roots" -ErrorAction SilentlyContinue).KitsRoot10
if ($kits -and (Test-Path "$kits\Include\*\um\Windows.h")) {
    $ver = (Get-ChildItem "$kits\Include" | Where-Object { Test-Path "$($_.FullName)\um\Windows.h" } | Sort-Object Name | Select-Object -Last 1).Name
    $inc = "$kits\Include\$ver"; $ucrt = "$kits\Lib\$ver\ucrt\x64"; $um = "$kits\Lib\$ver\um\x64"; $sdkbin = "$kits\bin\$ver\x64"
} else {
    $inc = (Get-ChildItem "$Tools\sdk\microsoft.windows.sdk.cpp\c\Include" | Sort-Object Name | Select-Object -Last 1).FullName
    $ucrt = "$Tools\sdk\microsoft.windows.sdk.cpp.x64\c\ucrt\x64"; $um = "$Tools\sdk\microsoft.windows.sdk.cpp.x64\c\um\x64"
    $sdkbin = (Get-ChildItem "$Tools\sdk\microsoft.windows.sdk.buildtools\bin" | Sort-Object Name | Select-Object -Last 1).FullName + "\x64"
}
$env:INCLUDE = "$msvc\include;$inc\ucrt;$inc\shared;$inc\um;$inc\winrt"
$env:LIB = "$msvc\lib\x64;$ucrt;$um"
$env:PATH = "$msvc\bin\Hostx64\x64;$sdkbin;$cuda\bin;$cuda\bin\x86_64;$scripts;$env:PATH"
$env:VCINSTALLDIR = "$vs\VC\"                     # the engine's CMake checks for it
