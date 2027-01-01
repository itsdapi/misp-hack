#!/bin/bash
set -eu
set -o pipefail

usage() {
  cat <<'EOF'
Usage: studio/packaging/build-macos.sh [--arch arm64|x64] [--sidecars-only]

Build repeatable native macOS arm64 or x86_64 MISP Studio packages from the
repository root. The default architecture is the host architecture.

Environment:
  PYTHON                         Python interpreter to use (default: python3)
  CARGO_TARGET_DIR               Cargo/Tauri target directory (default: builds/tauri-target)
  APPLE_SIGNING_IDENTITY         Optional Developer ID identity; default is ad hoc "-"
  MISP_MACOS_SIGN_IDENTITY       Alternative signing identity override
  MISP_LIBUSB                    Optional explicit path to a matching libusb dylib

The caller must run `npm ci` in studio/frontend and install studio/packaging/requirements-macos.txt
(plus a matching libusb available at build time) with the selected PYTHON.
This script never installs dependencies, notarizes, opens devices, or uses a GUI.
EOF
}

die() {
  printf 'build-macos: %s\n' "$*" >&2
  exit 1
}

ARCH=""
SIDECARS_ONLY=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --sidecars-only)
      SIDECARS_ONLY=1
      ;;
    --arch)
      [ "$#" -ge 2 ] || die "--arch requires arm64 or x64"
      ARCH="$2"
      shift
      ;;
    --arch=*)
      ARCH="${1#--arch=}"
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      usage >&2
      die "unknown argument: $1"
      ;;
  esac
  shift
done

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
CALLER_PWD="$PWD"
cd "$ROOT"

[ "$(uname -s)" = "Darwin" ] || die "this build script only runs on macOS"

if [ -z "$ARCH" ]; then
  case "$(uname -m)" in
    arm64) ARCH="arm64" ;;
    x86_64) ARCH="x64" ;;
    *) die "unsupported host architecture: $(uname -m)" ;;
  esac
fi

case "$ARCH" in
  arm64|aarch64)
    ARCH="arm64"
    TARGET_ARCH="arm64"
    TRIPLE="aarch64-apple-darwin"
    LABEL="arm64"
    ;;
  x64|x86_64)
    ARCH="x64"
    TARGET_ARCH="x86_64"
    TRIPLE="x86_64-apple-darwin"
    LABEL="x64"
    ;;
  *)
    die "unsupported architecture: $ARCH (use arm64 or x64)"
    ;;
esac

PYTHON_BIN="${PYTHON:-python3}"
case "$PYTHON_BIN" in
  /*) ;;
  */*) PYTHON_BIN="$CALLER_PWD/$PYTHON_BIN" ;;
  *)
    PYTHON_RESOLVED="$(command -v "$PYTHON_BIN" 2>/dev/null || true)"
    [ -n "$PYTHON_RESOLVED" ] || die "PYTHON interpreter not found: $PYTHON_BIN"
    case "$PYTHON_RESOLVED" in
      /*) PYTHON_BIN="$PYTHON_RESOLVED" ;;
      *) PYTHON_BIN="$CALLER_PWD/$PYTHON_RESOLVED" ;;
    esac
    ;;
esac
[ -x "$PYTHON_BIN" ] || die "PYTHON interpreter is not executable: $PYTHON_BIN"
export PYTHONDONTWRITEBYTECODE=1

"$PYTHON_BIN" "$SCRIPT_DIR/mac_packaging.py" check --arch "$TARGET_ARCH" \
  || die "Python dependency/architecture check failed"

for tool in lipo install_name_tool codesign; do
  command -v "$tool" >/dev/null 2>&1 || die "required macOS tool not found: $tool"
done

WORK_ROOT="$ROOT/builds/overnight/macos/$ARCH"
PYI_WORK="$WORK_ROOT/pyinstaller"
DIST_DIR="$ROOT/builds/sidecars"
mkdir -p "$PYI_WORK" "$DIST_DIR" "$WORK_ROOT/libusb"

LIBUSB_DYLIB="$("$PYTHON_BIN" "$SCRIPT_DIR/mac_packaging.py" stage-libusb \
  --arch "$TARGET_ARCH" --out "$WORK_ROOT/libusb")" \
  || die "could not stage libusb dylib"
[ -f "$LIBUSB_DYLIB" ] || die "staged libusb dylib is missing: $LIBUSB_DYLIB"

publish_sidecar() {
  source_binary="$1"
  destination_name="$2"
  temporary_name="$DIST_DIR/.$destination_name.tmp.$$"
  /usr/bin/install -m 0755 "$source_binary" "$temporary_name"
  /bin/mv -f "$temporary_name" "$DIST_DIR/$destination_name"
}

WORKER_NAME="misp-worker-$TRIPLE"
WORKER_DIST="$PYI_WORK/worker-dist"
rm -rf "$WORKER_DIST" "$PYI_WORK/worker-build" "$PYI_WORK/worker-spec"
mkdir -p "$WORKER_DIST" "$PYI_WORK/worker-build" "$PYI_WORK/worker-spec"

echo "Building worker sidecar for $TRIPLE..."
"$PYTHON_BIN" -m PyInstaller \
  --noconfirm --clean --onefile \
  --target-architecture "$TARGET_ARCH" \
  --name "$WORKER_NAME" \
  --distpath "$WORKER_DIST" \
  --workpath "$PYI_WORK/worker-build" \
  --specpath "$PYI_WORK/worker-spec" \
  --runtime-hook "$SCRIPT_DIR/mac_runtime_hook.py" \
  --add-binary "$LIBUSB_DYLIB:." \
  --paths "$ROOT" \
  --paths "$ROOT/tools" \
  --paths "$ROOT/tools/_vendored" \
  --paths "$ROOT/jl-misctools/firmware" \
  --paths "$ROOT/jl-uboot-tool" \
  --hidden-import usb.core \
  --hidden-import usb.util \
  --hidden-import usb.backend.libusb1 \
  --collect-submodules usb \
  --hidden-import serial \
  --hidden-import serial.tools.list_ports \
  --collect-submodules serial \
  --hidden-import yaml \
  --hidden-import tools.stream_tool \
  --hidden-import tools.cfg_tool_probe \
  --hidden-import tools.firmware_layout \
  --hidden-import tools.build_tuning \
  --hidden-import tools.build_stream_patch \
  --hidden-import tools.build_sector_patch \
  --hidden-import tools.build_tone_patch \
  --hidden-import tools.hardware.backend \
  --hidden-import tools.hardware.core \
  --hidden-import tools.hardware.transports.libusb \
  --hidden-import tools.hardware.identity \
  --hidden-import tools.hardware.session \
  --hidden-import stream_tool \
  --hidden-import firmware_layout \
  --hidden-import build_tone_patch \
  --hidden-import build_stream_patch \
  --hidden-import build_sector_patch \
  --hidden-import misp.firmware \
  --hidden-import misp.hardware_jobs \
  --hidden-import misp.hardware_helper \
  --hidden-import misp.preview \
  --hidden-import misp.config_capabilities \
  --hidden-import misp.profile \
  --hidden-import misp.codecs \
  --hidden-import misp.stream_model \
  --hidden-import misp.sound_flash \
  --hidden-import misp.snapshots \
  --hidden-import misp.log_export \
  --hidden-import misp.tuning \
  --add-data "$ROOT/jl-misctools/firmware/jltech:jl-misctools/firmware/jltech" \
  --add-data "$ROOT/jl-uboot-tool/data:jl-uboot-tool/data" \
  --add-data "$ROOT/tools/stream_tool.py:tools" \
  --add-data "$ROOT/tools/build_tone_patch.py:tools" \
  --add-data "$ROOT/tools/build_stream_patch.py:tools" \
  --add-data "$ROOT/tools/build_sector_patch.py:tools" \
  --add-data "$ROOT/tools/build_tuning.py:tools" \
  --add-data "$ROOT/tools/_vendored:tools/_vendored" \
  "$ROOT/misp/worker.py" \
  || die "PyInstaller worker build failed"

BUILT_WORKER="$WORKER_DIST/$WORKER_NAME"
[ -x "$BUILT_WORKER" ] || die "worker binary was not produced: $BUILT_WORKER"
"$PYTHON_BIN" "$SCRIPT_DIR/mac_packaging.py" verify-arch \
  --path "$BUILT_WORKER" --arch "$TARGET_ARCH" || die "worker architecture verification failed"
publish_sidecar "$BUILT_WORKER" "$WORKER_NAME"

HELPER_NAME="misp-hardware-helper-$TRIPLE"
HELPER_DIST="$PYI_WORK/helper-dist"
rm -rf "$HELPER_DIST" "$PYI_WORK/helper-build" "$PYI_WORK/helper-spec"
mkdir -p "$HELPER_DIST" "$PYI_WORK/helper-build" "$PYI_WORK/helper-spec"

echo "Building hardware helper sidecar for $TRIPLE..."
"$PYTHON_BIN" -m PyInstaller \
  --noconfirm --clean --onefile \
  --target-architecture "$TARGET_ARCH" \
  --name "$HELPER_NAME" \
  --distpath "$HELPER_DIST" \
  --workpath "$PYI_WORK/helper-build" \
  --specpath "$PYI_WORK/helper-spec" \
  --runtime-hook "$SCRIPT_DIR/mac_runtime_hook.py" \
  --add-binary "$LIBUSB_DYLIB:." \
  --paths "$ROOT" \
  --paths "$ROOT/tools" \
  --paths "$ROOT/tools/_vendored" \
  --paths "$ROOT/jl-misctools/firmware" \
  --paths "$ROOT/jl-uboot-tool" \
  --hidden-import usb.core \
  --hidden-import usb.util \
  --hidden-import usb.backend.libusb1 \
  --collect-submodules usb \
  --hidden-import serial \
  --hidden-import serial.tools.list_ports \
  --collect-submodules serial \
  --hidden-import yaml \
  --hidden-import tools.uboot \
  --hidden-import tools.cfg_tool_probe \
  --hidden-import tools.hardware.session \
  --hidden-import tools.hardware.core \
  --hidden-import tools.hardware.backend \
  --hidden-import tools.hardware.transports.libusb \
  --hidden-import tools.hardware.identity \
  --hidden-import tools.firmware_layout \
  --hidden-import tools.build_tuning \
  --hidden-import tools.build_stream_patch \
  --hidden-import tools.build_sector_patch \
  --hidden-import tools.build_tone_patch \
  --hidden-import stream_tool \
  --hidden-import firmware_layout \
  --hidden-import build_tone_patch \
  --hidden-import build_stream_patch \
  --hidden-import build_sector_patch \
  --hidden-import misp.sound_flash \
  --hidden-import misp.firmware \
  --hidden-import misp.tuning \
  --hidden-import scsiio.common \
  --hidden-import jltech.uboot \
  --hidden-import jltech.chipkeybin \
  --hidden-import jltech.cipher \
  --hidden-import jltech.crc \
  --hidden-import jltech.utils \
  --add-data "$ROOT/jl-uboot-tool/data:jl-uboot-tool/data" \
  --add-data "$ROOT/jl-misctools/firmware/jltech:jl-misctools/firmware/jltech" \
  --add-data "$ROOT/tools/stream_tool.py:tools" \
  --add-data "$ROOT/tools/build_tone_patch.py:tools" \
  --add-data "$ROOT/tools/build_stream_patch.py:tools" \
  --add-data "$ROOT/tools/build_sector_patch.py:tools" \
  --add-data "$ROOT/tools/build_tuning.py:tools" \
  --add-data "$ROOT/tools/_vendored:tools/_vendored" \
  "$ROOT/misp/hardware_helper.py" \
  || die "PyInstaller hardware helper build failed"

BUILT_HELPER="$HELPER_DIST/$HELPER_NAME"
[ -x "$BUILT_HELPER" ] || die "hardware helper binary was not produced: $BUILT_HELPER"
"$PYTHON_BIN" "$SCRIPT_DIR/mac_packaging.py" verify-arch \
  --path "$BUILT_HELPER" --arch "$TARGET_ARCH" || die "hardware helper architecture verification failed"
publish_sidecar "$BUILT_HELPER" "$HELPER_NAME"

"$PYTHON_BIN" "$SCRIPT_DIR/mac_packaging.py" smoke \
  --worker "$DIST_DIR/$WORKER_NAME" \
  --helper "$DIST_DIR/$HELPER_NAME" \
  --work "$WORK_ROOT/smoke" || die "offline sidecar smoke test failed"

echo "Sidecars ready:"
echo "  $DIST_DIR/$WORKER_NAME"
echo "  $DIST_DIR/$HELPER_NAME"

if [ "$SIDECARS_ONLY" -eq 1 ]; then
  exit 0
fi

if ! command -v cargo >/dev/null 2>&1 && [ -x "$ROOT/builds/toolchain/cargo/bin/cargo" ]; then
  export CARGO_HOME="$ROOT/builds/toolchain/cargo"
  export RUSTUP_HOME="$ROOT/builds/toolchain/rustup"
  export PATH="$CARGO_HOME/bin:$PATH"
fi
for tool in npm cargo hdiutil ditto; do
  command -v "$tool" >/dev/null 2>&1 || die "required build tool not found: $tool"
done
[ -x "$ROOT/studio/frontend/node_modules/.bin/tauri" ] \
  || die "frontend dependencies are missing; run npm ci in studio/frontend before invoking this script"

ENTITLEMENTS="$ROOT/builds/overnight/macos/entitlements.plist"
"$PYTHON_BIN" "$SCRIPT_DIR/mac_packaging.py" write-entitlements --path "$ENTITLEMENTS" \
  || die "could not generate macOS entitlements"

CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$ROOT/builds/tauri-target}"
case "$CARGO_TARGET_DIR" in
  /*) ;;
  *) CARGO_TARGET_DIR="$ROOT/$CARGO_TARGET_DIR" ;;
esac
mkdir -p "$CARGO_TARGET_DIR"

SIGN_IDENTITY="${MISP_MACOS_SIGN_IDENTITY:-${APPLE_SIGNING_IDENTITY:-}}"
if [ -z "$SIGN_IDENTITY" ]; then
  SIGN_IDENTITY="-"
fi
if [ "$SIGN_IDENTITY" = "-" ]; then
  echo "Signing app with ad hoc identity (default)."
else
  echo "Signing app with configured identity: $SIGN_IDENTITY"
fi
echo "Notarization is not performed by this script."

MACOS_CONFIG="$ROOT/studio/src-tauri/tauri.macos.release.conf.json"
VERSION_ARGS=()
if [ -n "${MISP_STUDIO_VERSION:-}" ]; then
  VERSION_CONFIG="$ROOT/builds/overnight/macos/tauri.version.conf.json"
  printf '{"version":"%s"}\n' "$MISP_STUDIO_VERSION" > "$VERSION_CONFIG"
  VERSION_ARGS=(--config "$VERSION_CONFIG")
fi
(
  cd "$ROOT/studio/frontend"
  /usr/bin/env \
    -u APPLE_ID \
    -u APPLE_PASSWORD \
    -u APPLE_TEAM_ID \
    -u APPLE_API_KEY \
    -u APPLE_API_ISSUER \
    -u APPLE_API_KEY_PATH \
    APPLE_SIGNING_IDENTITY="$SIGN_IDENTITY" \
    CARGO_TARGET_DIR="$CARGO_TARGET_DIR" \
    TAURI_APP_PATH="$ROOT/studio/src-tauri" \
    TAURI_FRONTEND_PATH="$ROOT/studio/frontend" \
    MISP_ROOT="$ROOT" \
    MISP_PYTHON="$PYTHON_BIN" \
    PYTHON="$PYTHON_BIN" \
    MISP_STUDIO_VERSION="${MISP_STUDIO_VERSION:-}" \
    MISP_STUDIO_COMMIT="${MISP_STUDIO_COMMIT:-}" \
    npm run tauri -- build \
      --config "$MACOS_CONFIG" \
      ${VERSION_ARGS[@]+"${VERSION_ARGS[@]}"} \
      --target "$TRIPLE" \
      --bundles app \
      -- --locked
) || die "Tauri app build failed"

BUNDLE_DIR="$CARGO_TARGET_DIR/$TRIPLE/release/bundle/macos"
APP_PATH="$BUNDLE_DIR/MISP Studio.app"
if [ ! -d "$APP_PATH" ]; then
  APP_PATH=""
  for candidate in "$BUNDLE_DIR"/*.app; do
    if [ -d "$candidate" ]; then
      [ -z "$APP_PATH" ] || die "multiple app bundles found under $BUNDLE_DIR"
      APP_PATH="$candidate"
    fi
  done
fi
[ -n "$APP_PATH" ] && [ -d "$APP_PATH" ] || die "Tauri app bundle was not found under $BUNDLE_DIR"
icon_name="$(plutil -extract CFBundleIconFile raw "$APP_PATH/Contents/Info.plist")"
cmp -s "$ROOT/studio/src-tauri/icons/macos/icon.icns" "$APP_PATH/Contents/Resources/$icon_name" \
  || die "The app bundle does not contain the expected macOS icon."

sign_code() {
  sign_target="$1"
  sign_entitlements="$2"
  if [ "$SIGN_IDENTITY" = "-" ]; then
    /usr/bin/codesign --force --options runtime \
      --entitlements "$sign_entitlements" --sign - "$sign_target"
  else
    /usr/bin/codesign --force --options runtime --timestamp \
      --entitlements "$sign_entitlements" --sign "$SIGN_IDENTITY" "$sign_target"
  fi
}

for bundled_sidecar in \
  "$APP_PATH/Contents/MacOS/misp-worker" \
  "$APP_PATH/Contents/MacOS/misp-hardware-helper"
do
  [ -x "$bundled_sidecar" ] || die "bundled sidecar is missing or not executable: $bundled_sidecar"
  sign_code "$bundled_sidecar" "$ENTITLEMENTS" || die "sidecar signing failed: $bundled_sidecar"
done
sign_code "$APP_PATH" "$ROOT/studio/src-tauri/Entitlements.plist" || die "app signing failed"
/usr/bin/codesign --verify --deep --strict "$APP_PATH" \
  || die "app signature verification failed"

if [ "$SIGN_IDENTITY" = "-" ]; then
  SIGN_INFO="$(/usr/bin/codesign -dv --verbose=2 "$APP_PATH" 2>&1 || true)"
  case "$SIGN_INFO" in
    *"Signature=adhoc"*) ;;
    *) die "requested ad hoc signing, but the app signature is not ad hoc" ;;
  esac
else
  SIGN_INFO="$(/usr/bin/codesign -dv --verbose=2 "$APP_PATH" 2>&1 || true)"
  case "$SIGN_INFO" in
    *"Authority="*) ;;
    *) die "requested identity signing, but no certificate authority is present on the app" ;;
  esac
fi

RELEASE_DIR="$ROOT/builds/release"
DMG_NAME="MISP-Studio-macOS-$LABEL.dmg"
DMG_PATH="$RELEASE_DIR/$DMG_NAME"
SHA_PATH="$DMG_PATH.sha256"
DMG_STAGE="$WORK_ROOT/dmg-root"
TEMP_DMG="$WORK_ROOT/$DMG_NAME"
TEMP_SHA="$WORK_ROOT/$DMG_NAME.sha256"
rm -rf "$DMG_STAGE"
rm -f "$TEMP_DMG" "$TEMP_SHA"
mkdir -p "$DMG_STAGE" "$RELEASE_DIR"

/usr/bin/ditto "$APP_PATH" "$DMG_STAGE/MISP Studio.app"
/bin/ln -s /Applications "$DMG_STAGE/Applications"

/usr/bin/hdiutil create \
  -volname "MISP Studio" \
  -srcfolder "$DMG_STAGE" \
  -ov \
  -format UDZO \
  "$TEMP_DMG" || die "hdiutil failed to create disk image"

if [ "$SIGN_IDENTITY" = "-" ]; then
  /usr/bin/codesign --force --sign - "$TEMP_DMG" || die "ad hoc DMG signing failed"
else
  /usr/bin/codesign --force --timestamp --sign "$SIGN_IDENTITY" "$TEMP_DMG" \
    || die "DMG signing failed"
fi
/usr/bin/codesign --verify --verbose=2 "$TEMP_DMG" || die "DMG signature verification failed"

/bin/mv -f "$TEMP_DMG" "$DMG_PATH"
(
  cd "$RELEASE_DIR"
  /usr/bin/shasum -a 256 "$DMG_NAME" > "$TEMP_SHA"
)
/bin/mv -f "$TEMP_SHA" "$SHA_PATH"

echo "App bundle: $APP_PATH"
echo "DMG: $DMG_PATH"
echo "SHA-256: $SHA_PATH"
if [ "$SIGN_IDENTITY" = "-" ]; then
  echo "Code signing: ad hoc; notarization: not performed or claimed"
else
  echo "Code signing: $SIGN_IDENTITY; notarization: not performed or claimed"
fi
