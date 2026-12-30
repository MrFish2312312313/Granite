# Make the Windows release: a small wizard, Granite-Setup.exe, and the parts it downloads from the GitHub release.
#   OutDir\Granite-Setup.exe      the file to give people
#   OutDir\parts\*               upload these to the release tagged vVERSION (the wizard knows their checksums)
#   -Offline  make one big Granite-Setup-VERSION-offline.exe instead, with everything inside
#   -BaseUrl  where the parts will be, to test against another server
#   -PartsVersion, -PartsDir  use the parts of an older release, and the folder that has them, when only granite\ and ui\ changed
#   -Bin      folder with granite-engine-sm89.exe, granite-engine-sm120.exe and the two cuBLAS DLLs (build-engine.ps1)
#   -Runtime  the embeddable Python 3.13 with engine\requirements.txt installed (docs\building.md)
param(
    [string]$Tools = $(if ($env:GRANITE_TOOLS) { $env:GRANITE_TOOLS } else { "C:\GraniteBuild" }),
    [string]$Bin = "$Tools\out",
    [string]$Runtime = "$Tools\runtime",
    [string]$OutDir = "",
    [string]$BaseUrl = "",
    [string]$PartsVersion = "",
    [string]$PartsDir = "",
    [switch]$Offline,
    [switch]$StageOnly
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $root "dist" }
$version = [regex]::Match([IO.File]::ReadAllText("$root\granite\__init__.py"), '__version__ = "(.+?)"').Groups[1].Value
$stage = "$Tools\stage"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force "$stage\engine\bin", $OutDir | Out-Null

function Copy-Tree($from, $to, [string[]]$skip = @()) {
    robocopy $from $to /E /NJH /NJS /NDL /NFL /NP /XD __pycache__ @skip | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "copy failed: $from" }
}
Copy-Tree "$root\granite" "$stage\granite"
Copy-Tree "$root\ui" "$stage\ui"
Copy-Tree $Runtime "$stage\runtime"
foreach ($e in "engine", "engine-rtx50") {
    New-Item -ItemType Directory -Force "$stage\$e\tools" | Out-Null
    Copy-Tree "$root\$e\serve" "$stage\$e\serve" "$root\$e\serve\tests"
    Copy-Tree "$root\$e\data" "$stage\$e\data" "$root\$e\data\bench"
    Copy-Item "$root\$e\tools\*.py" "$stage\$e\tools"
    Copy-Item "$root\$e\LICENSE", "$root\$e\THIRD_PARTY_LICENSES", "$root\$e\requirements.txt" "$stage\$e"
}
# both engine programs sit in engine\bin, beside the one copy of cuBLAS they share
Copy-Item "$root\LICENSE", "$root\NOTICE", "$root\assets\granite.ico" $stage
foreach ($f in "granite-engine-sm89.exe", "granite-engine-sm120.exe", "cublas64_13.dll", "cublasLt64_13.dll") { Copy-Item "$Bin\$f" "$stage\engine\bin" }
# the compiler writes source paths into the engines for error messages: blank the account name, keeping the length
$latin = [Text.Encoding]::GetEncoding(28591)
foreach ($f in Get-ChildItem "$stage\engine\bin\granite-engine-*.exe") {
    $text = $latin.GetString([IO.File]::ReadAllBytes($f.FullName))
    $clean = [regex]::Replace($text, "(?<=[\\/]Users[\\/])" + [regex]::Escape($env:USERNAME) + "(?=[\\/])", "x" * $env:USERNAME.Length)
    if ($clean.Length -ne $text.Length) { throw "$($f.Name) changed length" }
    [IO.File]::WriteAllBytes($f.FullName, $latin.GetBytes($clean))
}
if (-not (Test-Path "$Bin\Granite.exe")) { throw "Granite.exe is missing: run scripts\build-launcher.ps1" }
Copy-Item "$Bin\Granite.exe" $stage
"{0:n0} MB staged" -f ((Get-ChildItem -Recurse $stage | Measure-Object Length -Sum).Sum / 1MB)
if ($StageOnly) { return }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe", "$env:ProgramFiles\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 7 was not found." }
if (-not $PartsVersion) { $PartsVersion = $version }
elseif (-not $PartsDir) { throw "-PartsVersion also needs -PartsDir" }
if (-not $BaseUrl) { $BaseUrl = "https://github.com/MrFish2312312313/Granite/releases/download/v$PartsVersion" }
$defs = @("/DVersion=$version", "/DStage=$stage", "/DOut=$OutDir")
if (-not $Offline) {
    $parts = if ($PartsDir) { $PartsDir } else { "$OutDir\parts" }
    New-Item -ItemType Directory -Force $parts | Out-Null
    $bin = "engine/bin"
    $lists = [ordered]@{
        App    = @("--exclude=$bin", "*")
        Rtx40  = @("$bin/granite-engine-sm89.exe")
        Rtx50  = @("$bin/granite-engine-sm120.exe")
        Cublas = @("$bin/cublas64_13.dll", "$bin/cublasLt64_13.dll")
    }
    $jobs = foreach ($k in $lists.Keys) {
        # setup starts a solid .7z over for every file it takes out, so the part with 1,500 small files is a .zip
        $file = "$parts\granite-$PartsVersion-windows-$($k.ToLower())$(if ($k -eq "App") { ".zip" } else { ".7z" })"
        if ($PartsDir) { [pscustomobject]@{ Key = $k; File = $file; Tar = $null }; continue }
        if (Test-Path $file) { Remove-Item $file }
        $what = $lists[$k] | ForEach-Object { if ($_ -eq "*") { Get-ChildItem -Name $stage } else { $_ } }
        $tar = Start-Process "$env:SystemRoot\System32\tar.exe" -ArgumentList (@("-a", "-cf", "`"$file`"", "-C", "`"$stage`"") + $what) -PassThru -NoNewWindow
        $null = $tar.Handle                         # without this, ExitCode stays empty
        [pscustomobject]@{ Key = $k; File = $file; Tar = $tar }
    }
    foreach ($j in $jobs) {
        if ($j.Tar) {
            $j.Tar.WaitForExit()
            if ($j.Tar.ExitCode -ne 0) { throw "could not pack $($j.File)" }
        }
        $defs += "/D$($j.Key)Hash=$((Get-FileHash $j.File -Algorithm SHA256).Hash.ToLower())", "/D$($j.Key)Size=$((Get-Item $j.File).Length)"
    }
    $defs += "/DWeb", "/DBaseUrl=$BaseUrl", "/DPartsVersion=$PartsVersion"
}
& $iscc /Qp @defs "$root\installer\windows\granite.iss"
if ($LASTEXITCODE -ne 0) { throw "the setup did not compile" }
Get-ChildItem "$OutDir\Granite-Setup*.exe", "$OutDir\parts\*windows*" -ErrorAction SilentlyContinue | Select-Object Name, @{ n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
