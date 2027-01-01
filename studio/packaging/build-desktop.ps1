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

if ($Mode -eq 'dev') {
  # Share snapshots and flash history with installed builds.
  $env:LOCALAPPDATA = [Environment]::GetFolderPath('LocalApplicationData')
  $arguments = @('dev')
} else {
  & (Join-Path $PSScriptRoot 'build-worker.ps1') -Python $Python -Triple $Triple
  if ($LASTEXITCODE -ne 0) { throw 'Worker build failed' }

  if ($Mode -eq 'release') {
    $releaseConf = Join-Path $root 'studio/src-tauri/tauri.release.conf.json'
    $arguments = @('build', '--config', $releaseConf)
    if ($NoBundle) { $arguments += '--no-bundle' }
  } else {
    $arguments = @('build', '--debug', '--no-bundle')
  }
}

$arguments += $ExtraArgs
$frontend = Join-Path $root 'studio/frontend'
$env:TAURI_APP_PATH = Join-Path $root 'studio/src-tauri'
$env:TAURI_FRONTEND_PATH = $frontend
$env:CARGO_TARGET_DIR = Join-Path $root 'builds/tauri-target'
$pylib = Join-Path $root 'builds/overnight/pylib'
if ((Test-Path $pylib) -and (($env:PYTHONPATH -split ';') -notcontains $pylib)) {
  if ($env:PYTHONPATH) { $env:PYTHONPATH = "$pylib;$env:PYTHONPATH" }
  else { $env:PYTHONPATH = $pylib }
}
$npm = if ($env:MISP_NPM) { $env:MISP_NPM } else { 'npm.cmd' }
$ErrorActionPreference = 'Continue'
& $npm --prefix $frontend run tauri -- @arguments
exit $LASTEXITCODE
