param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Name,
    [string]$Distro = 'Arch',
    [int]$BootTimeoutSec = 12,
    [int]$FlashTimeoutSec = 120
)

$ErrorActionPreference = 'Stop'

$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$manifest = Join-Path $repo "builds\tuning\${Name}_sectors\${Name}_manifest.json"
if (-not (Test-Path $manifest)) {
    throw "Sector manifest not found: $manifest`nBuild it first: python3 tools/build_tuning.py <patch.json> --name $Name"
}

$usbipdCmd = Get-Command usbipd.exe -ErrorAction SilentlyContinue | Select-Object -First 1
$usbipd = if ($usbipdCmd) { $usbipdCmd.Source } else { $null }
if (-not $usbipd) {
    $usbipd = Join-Path $env:ProgramFiles 'usbipd-win\usbipd.exe'
}
if (-not (Test-Path $usbipd)) {
    throw "usbipd.exe not found. Install usbipd-win first."
}

function Get-UsbipdDevice {
    param([string]$VidPid)
    $text = (& $usbipd list 2>&1 | Out-String)
    foreach ($line in ($text -split "`r?`n")) {
        if ($line -match "^\s*(\d+-\d+)\s+$([regex]::Escape($VidPid))\b") {
            return @{
                BusId   = $Matches[1]
                Line    = $line
                Attached = ($line -match '\bAttached\b')
            }
        }
    }
    return $null
}

function Stop-Worker {
    param($Worker)
    if ($Worker -and -not $Worker.HasExited) {
        & taskkill.exe /PID $Worker.Id /T /F 2>&1 | Out-Null
    }
}

Write-Host "=== 1. load vhci-hcd in WSL ($Distro) ==="
& wsl.exe -d $Distro -u root -- bash -lc 'modprobe vhci-hcd'
if ($LASTEXITCODE -ne 0) { throw "Failed to load vhci-hcd in WSL distro '$Distro'" }

Write-Host "=== 2. ensure normal-mode speaker (3654:4655) is attached to WSL ==="
$app = Get-UsbipdDevice '3654:4655'
if (-not $app) {
    throw "Speaker USB device 3654:4655 not found in usbipd list. Plug it in / power it on."
}
if (-not $app.Attached) {
    Write-Host "Attaching busid $($app.BusId) to WSL ..."
    & $usbipd bind --busid $app.BusId 2>&1 | Out-Host
    & $usbipd attach --wsl $Distro --busid $app.BusId 2>&1 | Out-Host
    Start-Sleep -Milliseconds 500
    $app = Get-UsbipdDevice '3654:4655'
    if (-not ($app -and $app.Attached)) {
        throw "Could not attach 3654:4655 to WSL. Run once from an elevated PowerShell if the device is not shared yet."
    }
}

$repoForWsl = $repo -replace '\\', '/'
$wslRepo = (& wsl.exe -d $Distro -u root -- wslpath -a $repoForWsl 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $wslRepo) { throw "Could not resolve WSL path for $repo" }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$wslOut = "/tmp/misp-hack-flash/$Name-$stamp"
$winOut = Join-Path ([IO.Path]::GetTempPath()) "misp-hack-flash-$Name-$stamp"
New-Item -ItemType Directory -Force $winOut | Out-Null
$stdoutWin = Join-Path $winOut 'flash.log'
$stderrWin = Join-Path $winOut 'flash.err.log'
$token = [guid]::NewGuid().ToString('N')
$readyWin = Join-Path $repo ".flash_ready_$token"
$readyWsl = "$wslRepo/.flash_ready_$token"
Remove-Item $readyWin -ErrorAction SilentlyContinue

Write-Host "=== 3. start WSL flash worker ==="
function Quote-Arg {
    param([string]$Value)
    if ($Value -match '[\s"]') { return '"' + ($Value -replace '"', '\"') + '"' }
    return $Value
}
$workerArgs = @(
    '-d', $Distro, '-u', 'root', '--',
    'python3', '-u', "$wslRepo/tools/flash_sectors_wsl.py",
    '--repo', $wslRepo,
    '--name', $Name,
    '--out', $wslOut,
    '--ready', $readyWsl,
    '--timeout', '60'
) | ForEach-Object { Quote-Arg $_ }
$worker = Start-Process -FilePath 'wsl.exe' -ArgumentList $workerArgs -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutWin -RedirectStandardError $stderrWin -PassThru
$deadline = (Get-Date).AddSeconds(10)
while (-not (Test-Path $readyWin) -and (Get-Date) -lt $deadline -and -not $worker.HasExited) {
    Start-Sleep -Milliseconds 50
}
if (-not (Test-Path $readyWin)) {
    Stop-Worker $worker
    if (Test-Path $stdoutWin) { Get-Content $stdoutWin | Out-Host }
    if (Test-Path $stderrWin) { Get-Content $stderrWin | Out-Host }
    throw "Flash worker did not become ready"
}

Write-Host "=== 4. trigger UBOOT ==="
& wsl.exe -d $Distro -u root -- python3 "$wslRepo/tools/trigger_uboot.py"
if ($LASTEXITCODE -ne 0) {
    Stop-Worker $worker
    Remove-Item $readyWin -ErrorAction SilentlyContinue
    throw "UBOOT trigger failed"
}

Write-Host "=== 5. attach UBOOT device (4c4a:3442) to WSL ==="
$attached = $false
$deadline = (Get-Date).AddSeconds($BootTimeoutSec)
while (-not $attached -and (Get-Date) -lt $deadline) {
    $ub = Get-UsbipdDevice '4c4a:3442'
    if ($ub) {
        if (-not $ub.Attached) {
            & $usbipd bind --busid $ub.BusId 2>&1 | Out-Null
            & $usbipd attach --wsl $Distro --busid $ub.BusId 2>&1 | Out-Null
        }
        $check = Get-UsbipdDevice '4c4a:3442'
        if ($check -and $check.Attached) {
            $attached = $true
            break
        }
    }
    Start-Sleep -Milliseconds 50
}
if (-not $attached) {
    Stop-Worker $worker
    Remove-Item $readyWin -ErrorAction SilentlyContinue
    throw "UBOOT device 4c4a:3442 did not appear/attach within ${BootTimeoutSec}s"
}
Write-Host "UBOOT attached; waiting for flash and verification ..."

Write-Host "=== 6. wait for flash worker ==="
if (-not $worker.WaitForExit($FlashTimeoutSec * 1000)) {
    Stop-Worker $worker
    Remove-Item $readyWin -ErrorAction SilentlyContinue
    throw "Flash timed out after ${FlashTimeoutSec}s"
}
$worker.Refresh()
$rc = $worker.ExitCode
Remove-Item $readyWin -ErrorAction SilentlyContinue

Write-Host "=== 7. flash log ==="
if (Test-Path $stdoutWin) { Get-Content $stdoutWin | Out-Host }
if (Test-Path $stderrWin) {
    $errText = Get-Content $stderrWin -Raw
    if ($errText) { Write-Host $errText }
}
Write-Host "local log/captures: $winOut"
Write-Host "=== usbipd list after ==="
& $usbipd list 2>&1 | Out-Host

if ($rc -ne 0) {
    throw "Flash failed (worker exit code $rc)"
}
Write-Host "PASS: $Name flashed and readback-verified. Speaker should reboot into normal mode."
