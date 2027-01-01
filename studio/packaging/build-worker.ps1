param(
  [string]$Python = $env:MISP_PYTHON,
  [string]$Triple = 'x86_64-pc-windows-msvc'
)
$ErrorActionPreference = 'Stop'
if (-not $Python) { $Python = 'python' }
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$pylib = Join-Path $root 'builds/overnight/pylib'
$requirements = Join-Path $PSScriptRoot 'requirements-worker.txt'
$work = Join-Path $root 'builds/overnight/pyinstaller'
$dist = Join-Path $root 'builds/sidecars'
New-Item -ItemType Directory -Force -Path $work, $dist, $pylib | Out-Null
if (Test-Path $pylib) { $env:PYTHONPATH = "$pylib;$env:PYTHONPATH" }
$ErrorActionPreference = 'Continue'
& $Python -c "import serial, yaml" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host 'Installing worker Python requirements into builds/overnight/pylib...'
  & $Python -m pip install --disable-pip-version-check --no-warn-script-location --target $pylib -r $requirements
  if ($LASTEXITCODE -ne 0) { throw 'Worker requirements install failed' }
}
$ErrorActionPreference = 'Stop'

# Unprivileged worker: document I/O, job preparation and independent verification.
& $Python -m PyInstaller --noconfirm --clean --onefile `
  --name misp-worker `
  --distpath $dist `
  --workpath (Join-Path $work 'worker/build') `
  --specpath (Join-Path $work 'worker') `
  --paths $root `
  --paths (Join-Path $root 'jl-misctools/firmware') `
  --paths (Join-Path $root 'jl-uboot-tool') `
  --paths (Join-Path $root 'tools/_vendored') `
  --hidden-import tools.stream_tool `
  --hidden-import tools.cfg_tool_probe `
  --hidden-import tools.hardware.session `
  --hidden-import tools.hardware.windows.backend `
  --hidden-import tools.hardware.windows.devices `
  --hidden-import tools.hardware.windows.scsi `
  --hidden-import tools.hardware.windows.usbip `
  --hidden-import scsiio.common `
  --hidden-import scsiio.win32port `
  --hidden-import misp.firmware `
  --hidden-import misp.hardware_jobs `
  --hidden-import misp.preview `
  --hidden-import misp.config_capabilities `
  --hidden-import misp.profile `
  --hidden-import misp.codecs `
  --hidden-import misp.stream_model `
  --hidden-import misp.sound_flash `
  --hidden-import misp.snapshots `
  --hidden-import misp.log_export `
  --hidden-import tools.build_tuning `
  --hidden-import tools.build_stream_patch `
  --hidden-import tools.build_sector_patch `
  --hidden-import tools.build_tone_patch `
  --hidden-import serial `
  --collect-submodules serial `
  --add-data "$root\jl-misctools\firmware\jltech;jl-misctools/firmware/jltech" `
  --add-data "$root\tools\stream_tool.py;tools" `
  --add-data "$root\tools\build_tone_patch.py;tools" `
  --add-data "$root\tools\build_stream_patch.py;tools" `
  --add-data "$root\tools\build_sector_patch.py;tools" `
  --add-data "$root\tools\build_tuning.py;tools" `
  --add-data "$root\tools\_vendored;tools/_vendored" `
  (Join-Path $root 'misp/worker.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
$built = Join-Path $dist 'misp-worker.exe'
$sidecar = Join-Path $dist "misp-worker-$Triple.exe"
Copy-Item -Force $built $sidecar
Write-Host "Worker bundle: $built"
Write-Host "Tauri externalBin sidecar: $sidecar"

# Elevated hardware helper: extracts firmware and runs device-bound tuning jobs.
# The helper also builds the tuning against the firmware read in its loader session.
& $Python -m PyInstaller --noconfirm --clean --onefile `
  --name misp-hardware-helper `
  --distpath $dist `
  --workpath (Join-Path $work 'hardware-helper/build') `
  --specpath (Join-Path $work 'hardware-helper') `
  --paths $root `
  --paths (Join-Path $root 'tools') `
  --paths (Join-Path $root 'jl-misctools/firmware') `
  --paths (Join-Path $root 'jl-uboot-tool') `
  --paths (Join-Path $root 'tools/_vendored') `
  --hidden-import tools.uboot `
  --hidden-import tools.hardware.session `
  --hidden-import tools.hardware.windows.devices `
  --hidden-import tools.hardware.windows.scsi `
  --hidden-import tools.hardware.windows.usbip `
  --hidden-import tools.cfg_tool_probe `
  --hidden-import misp.sound_flash `
  --hidden-import misp.firmware `
  --hidden-import scsiio.common `
  --hidden-import scsiio.win32port `
  --hidden-import jltech.uboot `
  --hidden-import jltech.chipkeybin `
  --hidden-import jltech.cipher `
  --hidden-import jltech.crc `
  --hidden-import jltech.utils `
  --hidden-import yaml `
  --hidden-import serial.tools.list_ports `
  --collect-submodules serial `
  --add-data "$root\jl-uboot-tool\data;jl-uboot-tool/data" `
  (Join-Path $root 'misp/hardware_helper.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller hardware helper failed with exit code $LASTEXITCODE" }
$helperBuilt = Join-Path $dist 'misp-hardware-helper.exe'
$helperSidecar = Join-Path $dist "misp-hardware-helper-$Triple.exe"
Copy-Item -Force $helperBuilt $helperSidecar
Write-Host "Hardware helper: $helperBuilt"
Write-Host "Tauri externalBin sidecar: $helperSidecar"
