param(
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$TauriArgs
)
# Launch the Tauri CLI for the sibling studio/src-tauri project from any cwd.
# Example: powershell -ExecutionPolicy Bypass -File studio/tauri.ps1 dev
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$env:TAURI_APP_PATH = Join-Path $root 'src-tauri'
$env:TAURI_FRONTEND_PATH = $frontend
if (-not $env:MISP_PYTHON) { $env:MISP_PYTHON = 'python' }
$repoRoot = (Resolve-Path (Join-Path $root '..')).Path
$env:CARGO_TARGET_DIR = Join-Path $repoRoot 'builds/tauri-target'
$pylib = Join-Path $repoRoot 'builds/overnight/pylib'
if (Test-Path $pylib) {
  if ($env:PYTHONPATH) { $env:PYTHONPATH = "$pylib;$env:PYTHONPATH" }
  else { $env:PYTHONPATH = $pylib }
}
$envSetup = Join-Path $root 'packaging/msvc-env.ps1'
if (Test-Path $envSetup) {
  . $envSetup
  Initialize-MispBuildEnv -Root (Resolve-Path (Join-Path $root '..')).Path
}
$npm = if ($env:MISP_NPM) { $env:MISP_NPM } else { 'npm.cmd' }
$ErrorActionPreference = 'Continue'
& $npm --prefix $frontend run tauri -- @TauriArgs
exit $LASTEXITCODE
