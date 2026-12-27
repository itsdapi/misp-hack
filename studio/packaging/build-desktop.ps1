param(
  [ValidateSet('release', 'debug', 'worker', 'dev')]
  [string]$Mode = 'release',
  [switch]$NoBundle,
  [string]$Python = $env:MISP_PYTHON,
  [string]$Triple = 'x86_64-pc-windows-msvc',
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$ExtraArgs
)
# Repeatable local build entry point. Uses the private toolchain in
# builds/overnight when present, otherwise a complete system Rust/MSVC/SDK.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../..").Path
if (-not $Python) { $Python = 'python' }
$env:MISP_PYTHON = $Python
$env:LOCALAPPDATA = Join-Path $root 'builds/overnight/localappdata'
New-Item -ItemType Directory -Force -Path $env:LOCALAPPDATA | Out-Null

if ($Mode -eq 'worker') {
  & (Join-Path $PSScriptRoot 'build-worker.ps1') -Python $Python -Triple $Triple
  exit $LASTEXITCODE
}

. (Join-Path $PSScriptRoot 'msvc-env.ps1')
Initialize-MispBuildEnv -Root $root

$tauri = Join-Path $root 'studio/tauri.ps1'
if ($Mode -eq 'dev') {
  # Dev runs are normal app sessions: use the real per-user LocalAppData so
  # snapshots and flash history are shared with installed builds.
  $env:LOCALAPPDATA = [Environment]::GetFolderPath('LocalApplicationData')
  & $tauri dev @ExtraArgs
  exit $LASTEXITCODE
}

& (Join-Path $PSScriptRoot 'build-worker.ps1') -Python $Python -Triple $Triple
if ($LASTEXITCODE -ne 0) { throw 'Worker build failed' }

$releaseConf = Join-Path $root 'studio/src-tauri/tauri.release.conf.json'
if ($Mode -eq 'release') {
  $arguments = @('build', '--config', $releaseConf)
  if ($NoBundle) { $arguments += '--no-bundle' }
  $arguments += $ExtraArgs
  & $tauri @arguments
  exit $LASTEXITCODE
}

# Debug shell uses the Python worker from the repository (MISP_PYTHON) and the
# base config (no bundled sidecar); useful for local diagnostics without NSIS.
$arguments = @('build', '--debug', '--no-bundle')
$arguments += $ExtraArgs
& $tauri @arguments
exit $LASTEXITCODE
