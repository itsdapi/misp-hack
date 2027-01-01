#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'HELP'
Usage: bash studio/packaging/build-desktop.sh -Mode dev|debug|worker|release [options]
  dev       Start Tauri with hot reload (use --web for Vite only)
  debug     Build a debug executable without creating a bundle
  worker    Package and check the Python worker and hardware helper
  release   Build the app, DMG and checksum (default)
HELP
}

mode=release
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  -Mode|--mode) mode="${2:-}"; [ -n "$mode" ] || { usage >&2; exit 2; }; shift 2 ;;
  "") ;;
  *) usage >&2; exit 2 ;;
esac

source_path="${BASH_SOURCE[0]}"
while [ -L "$source_path" ]; do
  case "$source_path" in
    */*) source_parent="${source_path%/*}" ;;
    *) source_parent="." ;;
  esac
  [ -n "$source_parent" ] || source_parent="/"
  source_dir="$(CDPATH= cd -P -- "$source_parent" && pwd -P)"
  source_path="$(readlink "$source_path")"
  case "$source_path" in
    /*) ;;
    *) source_path="$source_dir/$source_path" ;;
  esac
done

case "$source_path" in
  */*) script_parent="${source_path%/*}" ;;
  *) script_parent="." ;;
esac
[ -n "$script_parent" ] || script_parent="/"
here="$(CDPATH= cd -P -- "$script_parent" && pwd -P)"
case "$mode" in
  dev)
    if [[ "${1:-}" == --web ]]; then mode=web; shift; fi
    if [[ "${1:-}" == -- ]]; then shift; fi
    ;;
  debug) ;;
  worker|release)
    export PYTHON="${PYTHON:-${MISP_PYTHON:-}}"
    if [[ -z "$PYTHON" && -x "$here/../../.venv/bin/python" ]]; then
      export PYTHON="$here/../../.venv/bin/python"
    fi
    if [[ "$mode" == worker ]]; then set -- --sidecars-only "$@"; fi
    exec bash "$here/build-macos.sh" "$@"
    ;;
  *) usage >&2; exit 2 ;;
esac

studio_dir="$(CDPATH= cd -P -- "$here/.." && pwd -P)"
repo_root="$(CDPATH= cd -P -- "$studio_dir/.." && pwd -P)"
frontend_dir="$studio_dir/frontend"
tauri_app_dir="$studio_dir/src-tauri"
caller_pwd="$(pwd -P)"

make_absolute() {
  local path_value="$1"
  case "$path_value" in
    /*) printf '%s\n' "$path_value" ;;
    *) printf '%s/%s\n' "$caller_pwd" "$path_value" ;;
  esac
}

resolve_python_env() {
  local python_value="$1"
  local resolved

  case "$python_value" in
    /*)
      printf '%s\n' "$python_value"
      ;;
    */*)
      printf '%s/%s\n' "$caller_pwd" "$python_value"
      ;;
    *)
      resolved="$(command -v "$python_value" 2>/dev/null || true)"
      [ -n "$resolved" ] || return 1
      case "$resolved" in
        /*) printf '%s\n' "$resolved" ;;
        */*) printf '%s/%s\n' "$caller_pwd" "$resolved" ;;
        *) return 1 ;;
      esac
      ;;
  esac
}

export MISP_ROOT="$repo_root"
export TAURI_APP_PATH="$tauri_app_dir"
export TAURI_FRONTEND_PATH="$frontend_dir"

if [ -n "${CARGO_TARGET_DIR:-}" ]; then
  CARGO_TARGET_DIR="$(make_absolute "$CARGO_TARGET_DIR")"
else
  CARGO_TARGET_DIR="$repo_root/builds/tauri-target"
fi
export CARGO_TARGET_DIR

python_candidate=""
python_resolve_failed=0
if [ -n "${MISP_PYTHON:-}" ]; then
  if ! python_candidate="$(resolve_python_env "$MISP_PYTHON")"; then
    python_resolve_failed=1
  fi
elif [ -x "$repo_root/.venv/bin/python" ]; then
  python_candidate="$repo_root/.venv/bin/python"
fi

require_command() {
  local command_name="$1"
  local hint="$2"

  if ! command -v "$command_name" >/dev/null 2>&1; then
    printf 'error: %s was not found in PATH.\n%s\n' "$command_name" "$hint" >&2
    exit 1
  fi
}

require_frontend_tool() {
  local tool_name="$1"
  local tool_path="$frontend_dir/node_modules/.bin/$tool_name"

  if [ ! -x "$tool_path" ]; then
    printf 'error: frontend dependency "%s" is missing.\n' "$tool_name" >&2
    printf 'Install frontend dependencies manually:\n  npm --prefix "%s" install\n' "$frontend_dir" >&2
    exit 1
  fi
}

if [ "$mode" = "web" ]; then
  require_command "npm" "Install Node.js (which includes npm) from https://nodejs.org, then open a new terminal."
  require_frontend_tool "vite"

  if [ -n "$python_candidate" ] && [ "$python_resolve_failed" -eq 0 ]; then
    export MISP_PYTHON="$python_candidate"
  fi

  exec npm --prefix "$frontend_dir" run dev -- "$@"
fi

if [ "$python_resolve_failed" -ne 0 ] || [ -z "$python_candidate" ]; then
  cat >&2 <<EOF
error: no Python interpreter was found.
Expected the repository virtual environment at:
  $repo_root/.venv/bin/python
Create it manually with "python3 -m venv .venv", or set MISP_PYTHON to an
interpreter path or command name, for example:
  MISP_PYTHON=/opt/homebrew/bin/python3 "$here/build-desktop.sh" -Mode "$mode"
EOF
  exit 1
fi

if [ ! -f "$python_candidate" ] || [ ! -x "$python_candidate" ]; then
  cat >&2 <<EOF
error: MISP_PYTHON is not an executable Python interpreter:
  $python_candidate
Set MISP_PYTHON to an absolute Python 3 executable, or create the repository
virtual environment at $repo_root/.venv/bin/python.
EOF
  exit 1
fi
export MISP_PYTHON="$python_candidate"

require_command "npm" "Install Node.js (which includes npm) from https://nodejs.org, then open a new terminal."
# Local toolchains are optional and never override an installed Rust.
if ! command -v cargo >/dev/null 2>&1 && [ -x "$repo_root/builds/toolchain/cargo/bin/cargo" ]; then
  export CARGO_HOME="$repo_root/builds/toolchain/cargo"
  export RUSTUP_HOME="$repo_root/builds/toolchain/rustup"
  export PATH="$CARGO_HOME/bin:$PATH"
fi
require_command "cargo" "Install Rust from https://rustup.rs, then open a new terminal. On macOS, also install the Xcode Command Line Tools if needed: xcode-select --install"
require_frontend_tool "vite"
require_frontend_tool "tauri"

if [ "$mode" = "debug" ]; then
  exec npm --prefix "$frontend_dir" run tauri -- build --debug --no-bundle "$@"
fi
exec npm --prefix "$frontend_dir" run tauri -- dev "$@"
