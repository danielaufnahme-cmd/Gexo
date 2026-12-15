# Gexo setup for Windows.
#
# Run it from the cloned Gexo folder in PowerShell:
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# What it does:
#   1. finds Python 3.9 or newer
#   2. gets the GVM (the virtual machine, written in Rust): downloads the ready-made
#      one for this version, or builds it with Rust (cargo) if there is none
#   3. makes a private Python environment in %USERPROFILE%\.gexo\venv for the compiler
#   4. installs Gexo into it (editable: `git pull` updates Gexo)
#   5. puts a `gexo` command in %USERPROFILE%\.gexo\bin and adds that folder to your PATH
#
# To remove Gexo again: delete the folder %USERPROFILE%\.gexo
# and remove %USERPROFILE%\.gexo\bin from your user PATH.

$ErrorActionPreference = "Stop"

$GexoSrc = $PSScriptRoot
$GexoHome = Join-Path $env:USERPROFILE ".gexo"
$BinDir = Join-Path $GexoHome "bin"

function Say($text) { Write-Host "gexo setup: $text" }
function Fail($text) { Write-Host "gexo setup: $text" -ForegroundColor Red; exit 1 }

# 1. Python 3.9+  (the "py" launcher first, then "python")
$VersionCheck = "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"
$exe = $null
$pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c $VersionCheck 2>$null
    if ($LASTEXITCODE -eq 0) { $exe = "py"; $pyArgs = @("-3") }
}
if (-not $exe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    # "python" can be the Microsoft Store placeholder; the version check fails for it
    & python -c $VersionCheck 2>$null
    if ($LASTEXITCODE -eq 0) { $exe = "python" }
}
if (-not $exe) {
    Fail "Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
}
Say ("using " + (& $exe @pyArgs --version))

# 2. the GVM: a ready-made one from the GitHub Release of this version,
#    otherwise build it with Rust (cargo)
& $exe @pyArgs -c "import sys; sys.path.insert(0, sys.argv[1]); import gexo_tools; sys.exit(0 if gexo_tools.download_gvm(sys.argv[1]) else 1)" $GexoSrc
if ($LASTEXITCODE -eq 0) {
    Say "using the prebuilt GVM"
} else {
    $Cargo = (Get-Command cargo -ErrorAction SilentlyContinue).Source
    if (-not $Cargo) {
        $Fallback = Join-Path $env:USERPROFILE ".cargo\bin\cargo.exe"
        if (Test-Path $Fallback) { $Cargo = $Fallback }
    }
    if (-not $Cargo) {
        Fail "Rust is needed to build the GVM. Install it from https://rustup.rs (accept the Visual Studio build tools it offers) and run this again."
    }
    & $Cargo --version *> $null
    if ($LASTEXITCODE -ne 0) { Fail "Rust is installed but has no toolchain yet. Run: rustup default stable" }
    Say ("building the GVM with " + (& $Cargo --version))
    & $Cargo build --release --quiet --manifest-path (Join-Path $GexoSrc "gvm\Cargo.toml")
    if ($LASTEXITCODE -ne 0) { Fail "building the GVM failed (cargo needs an internet connection the first time)." }
}

# 3. private environment
& $exe @pyArgs -m venv (Join-Path $GexoHome "venv")
if ($LASTEXITCODE -ne 0) { Fail "could not create a Python environment." }
$VenvPython = Join-Path $GexoHome "venv\Scripts\python.exe"

# 4. install Gexo
Say "installing Gexo from $GexoSrc"
& $VenvPython -m pip install --quiet --disable-pip-version-check --editable $GexoSrc
if ($LASTEXITCODE -ne 0) { Fail "installing failed (pip needs an internet connection the first time)." }

# 5. the gexo command: a small gexo.cmd in .gexo\bin, so only `gexo` is added to PATH
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$GexoExe = Join-Path $GexoHome "venv\Scripts\gexo.exe"
Set-Content -Path (Join-Path $BinDir "gexo.cmd") -Value "@`"$GexoExe`" %*" -Encoding ASCII

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath) { $UserPath = "" }
$OnPath = ($UserPath -split ";") -contains $BinDir
if (-not $OnPath) {
    $NewPath = if ($UserPath) { "$UserPath;$BinDir" } else { $BinDir }
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    Say "added $BinDir to your PATH"
}
$env:Path = "$env:Path;$BinDir"

# check
& (Join-Path $BinDir "gexo.cmd") *> $null
if ($LASTEXITCODE -gt 1) { Fail "the gexo command does not start." }
Say "done. Try:  gexo run examples\hello.gx"
if (-not $OnPath) { Say "open a new terminal first, so it finds the gexo command." }
