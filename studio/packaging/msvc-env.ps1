# Dot-source this file, then call: Initialize-MispBuildEnv -Root <repo root>
# Sets up a private Rust toolchain (builds/overnight/rust) and either the
# system MSVC + Windows SDK or the private xwin SDK + SDK BuildTools rc.exe
# stored under builds/overnight. Never modifies the system or requires admin.
function Initialize-MispBuildEnv {
  param([string]$Root = (Resolve-Path "$PSScriptRoot/../..").Path)
  $privateRust = Join-Path $Root 'builds/overnight/rust'
  $privateCargo = Join-Path $privateRust 'cargo/bin/cargo.exe'
  if (Test-Path $privateCargo) {
    $env:CARGO_HOME = Join-Path $privateRust 'cargo'
    $env:RUSTUP_HOME = Join-Path $privateRust 'rustup'
    $env:Path = "$(Join-Path $privateRust 'cargo\bin');$env:Path"
  }
  $env:CARGO_HTTP_CHECK_REVOKE = 'false'

  $vswhere = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
  $vs = $null
  if (Test-Path $vswhere) {
    $ErrorActionPreference = 'Continue'
    $vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
  }
  if (-not $vs) {
    foreach ($candidate in @(
        'C:\Program Files\Microsoft Visual Studio\2022\Community',
        'C:\Program Files\Microsoft Visual Studio\2022\BuildTools',
        'C:\Program Files\Microsoft Visual Studio\2022\Professional',
        'C:\Program Files\Microsoft Visual Studio\2022\Enterprise',
        'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools')) {
      if (Test-Path (Join-Path $candidate 'VC\Tools\MSVC')) { $vs = $candidate; break }
    }
  }
  if (-not $vs) { throw 'MSVC C++ build tools not found (Visual Studio 2022 with MSVC required).' }
  $msvc = Get-ChildItem (Join-Path $vs 'VC\Tools\MSVC') -Directory | Sort-Object Name -Descending | Select-Object -First 1
  if (-not $msvc) { throw 'MSVC toolset not found under Visual Studio.' }
  $vsBin = Join-Path $msvc.FullName 'bin/Hostx64/x64'
  $linkExe = Join-Path $vsBin 'link.exe'
  if (-not (Test-Path $linkExe)) { throw "MSVC linker not found: $linkExe" }

  $sdkRoot = 'C:\Program Files (x86)\Windows Kits\10'
  $usePrivate = $false
  $sdkVersion = $null
  if (Test-Path (Join-Path $sdkRoot 'Lib')) {
    $sdkVersion = Get-ChildItem (Join-Path $sdkRoot 'Lib') -Directory |
      Where-Object { Test-Path (Join-Path $_.FullName 'um/x64/kernel32.lib') } |
      Sort-Object Name -Descending | Select-Object -First 1
  }
  $xwin = Join-Path $Root 'builds/overnight/xwin-splat'
  if (-not $sdkVersion) {
    $usePrivate = $true
    if (-not (Test-Path (Join-Path $xwin 'sdk/include'))) {
      throw 'Windows SDK not found and private xwin SDK missing (run studio/packaging/prepare-build-tools.ps1 first).'
    }
  }
  if (-not $usePrivate) {
    $envVersion = $sdkVersion.Name
    $inc = @(
      (Join-Path $msvc.FullName 'include'),
      (Join-Path $sdkRoot "Include/$envVersion/ucrt"),
      (Join-Path $sdkRoot "Include/$envVersion/um"),
      (Join-Path $sdkRoot "Include/$envVersion/shared"),
      (Join-Path $sdkRoot "Include/$envVersion/winrt"),
      (Join-Path $sdkRoot "Include/$envVersion/cppwinrt")
    ) | Where-Object { Test-Path $_ }
    $lib = @(
      (Join-Path $msvc.FullName 'lib/x64'),
      (Join-Path $sdkRoot "Lib/$envVersion/ucrt/x64"),
      (Join-Path $sdkRoot "Lib/$envVersion/um/x64")
    ) | Where-Object { Test-Path $_ }
    $env:INCLUDE = $inc -join ';'
    $env:LIB = $lib -join ';'
    $sdkBin = Join-Path $sdkRoot "bin/$envVersion/x64"
    $env:Path = "$vsBin;$sdkBin;$env:Path"
    Remove-Item Env:CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER -ErrorAction SilentlyContinue
    return
  }

  $sdkIncRoot = Join-Path $xwin 'sdk/include'
  $sdkLibRoot = Join-Path $xwin 'sdk/lib'
  if (-not (Test-Path (Join-Path $sdkIncRoot 'um/Windows.h')) -or
      -not (Test-Path (Join-Path $sdkLibRoot 'um/x86_64/kernel32.Lib'))) {
    throw 'Private xwin SDK layout is incomplete.'
  }
  $rcDir = Join-Path $Root 'builds/overnight/tools/sdkbuildtools/pkg2/bin/10.0.26100.0/x64'
  if (-not (Test-Path (Join-Path $rcDir 'rc.exe'))) { throw 'Private SDK rc.exe not found (run prepare-build-tools.ps1).' }
  $inc = @(
    (Join-Path $xwin 'crt/include'),
    (Join-Path $sdkIncRoot 'ucrt'),
    (Join-Path $sdkIncRoot 'um'),
    (Join-Path $sdkIncRoot 'shared'),
    (Join-Path $sdkIncRoot 'winrt'),
    (Join-Path $sdkIncRoot 'cppwinrt')
  ) | Where-Object { Test-Path $_ }
  $lib = @(
    (Join-Path $xwin 'crt/lib/x86_64'),
    (Join-Path $sdkLibRoot 'um/x86_64'),
    (Join-Path $sdkLibRoot 'ucrt/x86_64')
  ) | Where-Object { Test-Path $_ }
  $env:INCLUDE = $inc -join ';'
  $env:LIB = $lib -join ';'
  $env:Path = "$vsBin;$rcDir;$env:Path"

  $tools = Join-Path $Root 'builds/overnight/tools'
  New-Item -ItemType Directory -Force -Path $tools | Out-Null
  $wrapper = Join-Path $tools 'msvc-link.cmd'
  @"
@echo off
setlocal
set "PATH=$vsBin;$rcDir;%PATH%"
set "LIB=$($env:LIB)"
set "INCLUDE=$($env:INCLUDE)"
"$linkExe" %*
"@ | Set-Content -Encoding ASCII $wrapper
  $env:CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER = $wrapper
}
