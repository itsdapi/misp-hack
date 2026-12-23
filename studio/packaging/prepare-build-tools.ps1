param(
  [string]$Python = $env:MISP_PYTHON,
  [string]$RustToolchain = 'stable-x86_64-pc-windows-msvc'
)
# Optional bootstrap for machines without a complete Rust/MSVC/SDK/PyInstaller setup.
# Everything is installed inside builds/overnight (git-ignored); no admin rights,
# no PATH/registry/system changes, no global package installs.
$ErrorActionPreference = 'Stop'
if (-not $Python) { $Python = 'python' }
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$overnight = Join-Path $root 'builds/overnight'
$tools = Join-Path $overnight 'tools'
$rust = Join-Path $overnight 'rust'
New-Item -ItemType Directory -Force -Path $tools, $rust, (Join-Path $overnight 'pylib') | Out-Null

# 1. Official Rust toolchain (rustup-init.exe from static.rust-lang.org).
$cargo = Join-Path $rust 'cargo/bin/cargo.exe'
if (-not (Test-Path $cargo)) {
  $rustup = Join-Path $tools 'rustup-init.exe'
  if (-not (Test-Path $rustup)) {
    & curl.exe -sSL --fail -o $rustup 'https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe'
    if ($LASTEXITCODE -ne 0) { throw 'Failed to download rustup-init.exe' }
  }
  $env:RUSTUP_HOME = Join-Path $rust 'rustup'
  $env:CARGO_HOME = Join-Path $rust 'cargo'
  & $rustup -y --no-modify-path --profile minimal --default-toolchain $RustToolchain
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path $cargo)) { throw 'Rust toolchain install failed' }
} else {
  Write-Host "Rust already present: $cargo"
}

# 2. PyInstaller + worker runtime requirements (private --target directory).
$pylib = Join-Path $overnight 'pylib'
$workerRequirements = Join-Path $PSScriptRoot 'requirements-worker.txt'
if (-not (Test-Path (Join-Path $pylib 'PyInstaller'))) {
  $ErrorActionPreference = 'Continue'
  & $Python -m pip install --disable-pip-version-check --no-warn-script-location --target $pylib pyinstaller
  if ($LASTEXITCODE -ne 0) { throw 'PyInstaller install failed' }
  $ErrorActionPreference = 'Stop'
} else {
  Write-Host 'PyInstaller already present in builds/overnight/pylib'
}
if (-not (Test-Path (Join-Path $pylib 'serial/__init__.py'))) {
  $ErrorActionPreference = 'Continue'
  & $Python -m pip install --disable-pip-version-check --no-warn-script-location --target $pylib -r $workerRequirements
  if ($LASTEXITCODE -ne 0) { throw 'Worker requirements install failed' }
  $ErrorActionPreference = 'Stop'
} else {
  Write-Host 'Worker requirements (pyserial) already present in builds/overnight/pylib'
}

# 3. Windows SDK headers/libs via xwin (official prebuilt release, Microsoft packages).
$xwinDir = Join-Path $tools 'xwin'
$xwinExe = Get-ChildItem $xwinDir -Recurse -Filter xwin.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $xwinExe) {
  $archive = Join-Path $tools 'xwin.tar.gz'
  & curl.exe -sSL --fail -o $archive 'https://github.com/Jake-Shadle/xwin/releases/download/0.10.0/xwin-0.10.0-x86_64-pc-windows-msvc.tar.gz'
  if ($LASTEXITCODE -ne 0) { throw 'Failed to download xwin' }
  New-Item -ItemType Directory -Force -Path $xwinDir | Out-Null
  tar.exe -xzf $archive -C $xwinDir
  if ($LASTEXITCODE -ne 0) { throw 'Failed to extract xwin' }
  $xwinExe = Get-ChildItem $xwinDir -Recurse -Filter xwin.exe | Select-Object -First 1
}
$xwinSplat = Join-Path $overnight 'xwin-splat'
if (-not (Test-Path (Join-Path $xwinSplat 'sdk/include/um/Windows.h'))) {
  $ErrorActionPreference = 'Continue'
  & $xwinExe.FullName --accept-license --http-retry 5 --cache-dir (Join-Path $overnight 'xwin-cache') `
    splat --disable-symlinks --output $xwinSplat
  $ErrorActionPreference = 'Stop'
  if (-not (Test-Path (Join-Path $xwinSplat 'sdk/include/um/Windows.h'))) { throw 'xwin splat did not produce an SDK' }
} else {
  Write-Host 'Private xwin SDK already present in builds/overnight/xwin-splat'
}

# 4. Windows SDK BuildTools (rc.exe/rcdll.dll) from the official Microsoft NuGet package.
$rcDir = Join-Path $tools 'sdkbuildtools/pkg2/bin/10.0.26100.0/x64'
if (-not (Test-Path (Join-Path $rcDir 'rc.exe'))) {
  $pkg = Join-Path $tools 'sdkbuildtools/sdkbt.zip'
  New-Item -ItemType Directory -Force -Path (Split-Path $pkg) | Out-Null
  & curl.exe -sSL --fail -m 180 -o $pkg 'https://api.nuget.org/v3-flatcontainer/microsoft.windows.sdk.buildtools/10.0.26100.9457/microsoft.windows.sdk.buildtools.10.0.26100.9457.nupkg'
  if ($LASTEXITCODE -ne 0) { throw 'Failed to download Windows SDK BuildTools' }
  Expand-Archive -Force $pkg (Join-Path $tools 'sdkbuildtools/pkg2')
  if (-not (Test-Path (Join-Path $rcDir 'rc.exe'))) { throw 'rc.exe missing from SDK BuildTools package' }
} else {
  Write-Host 'Private SDK rc.exe already present'
}

# 5. Sanity check: private environment resolves an MSVC linker and SDK.
. (Join-Path $PSScriptRoot 'msvc-env.ps1')
Initialize-MispBuildEnv -Root $root
Write-Host 'Private build environment ready (Rust, MSVC linker, Windows SDK, rc.exe, PyInstaller).'
