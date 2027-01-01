#!/usr/bin/env python3
"""Offline helpers used by build-macos.sh for inspection and smoke testing."""
from __future__ import annotations

import argparse
import ctypes.util
import importlib
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterator


def _normalize_arch(value: str) -> str:
    normalized = value.strip().lower()
    if normalized in ("arm64", "aarch64"):
        return "arm64"
    if normalized in ("x86_64", "x64", "amd64"):
        return "x86_64"
    raise RuntimeError(f"unsupported macOS architecture: {value}")


def _run(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            check=True,
            text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
        )
    except FileNotFoundError as error:
        raise RuntimeError(f"required macOS tool not found: {command[0]}") from error
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip()
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(f"{' '.join(command)} failed{suffix}") from error


def _lipo_archs(path: Path) -> set[str]:
    result = _run(["/usr/bin/lipo", "-archs", str(path)], capture=True)
    return {_normalize_arch(item) for item in result.stdout.split()}


def _libusb_candidates() -> Iterator[Path]:
    explicit = os.environ.get("MISP_LIBUSB", "").strip()
    if explicit:
        yield Path(explicit)

    prefixes: list[Path] = []
    homebrew_prefix = os.environ.get("HOMEBREW_PREFIX", "").strip()
    if homebrew_prefix:
        prefixes.append(Path(homebrew_prefix))
    prefixes.extend((Path("/opt/homebrew"), Path("/usr/local")))
    for prefix in prefixes:
        yield prefix / "opt" / "libusb" / "lib" / "libusb-1.0.dylib"
        yield prefix / "opt" / "libusb" / "lib" / "libusb-1.0.0.dylib"
        yield prefix / "lib" / "libusb-1.0.dylib"
        yield prefix / "lib" / "libusb-1.0.0.dylib"

    yield Path("/opt/local/lib/libusb-1.0.dylib")
    yield Path("/opt/local/lib/libusb-1.0.0.dylib")

    if importlib.util.find_spec("libusb_package") is not None:
        try:
            package = importlib.import_module("libusb_package")
            getter = getattr(package, "get_library_path", None)
            if callable(getter):
                yield Path(str(getter()))
        except Exception:
            pass

    discovered = ctypes.util.find_library("usb-1.0")
    if discovered:
        yield Path(discovered)


def command_check(args: argparse.Namespace) -> None:
    if platform.system() != "Darwin":
        raise RuntimeError("build-macos.sh must run on macOS")
    target = _normalize_arch(args.arch)
    current = _normalize_arch(platform.machine())
    if current != target:
        raise RuntimeError(
            f"{target} sidecars require a {target} Python interpreter; selected interpreter is {current}. "
            "Set PYTHON to a native interpreter for the requested architecture."
        )
    missing = []
    for module in ("PyInstaller", "usb", "serial", "yaml"):
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(module)
    if missing:
        raise RuntimeError(
            "selected Python is missing " + ", ".join(missing)
            + "; install studio/packaging/requirements-macos.txt with that interpreter before running this script"
        )
    print(f"Python {platform.python_version()} ({current}) with PyInstaller, PyUSB, pyserial and PyYAML")


def command_stage_libusb(args: argparse.Namespace) -> None:
    target = _normalize_arch(args.arch)
    rejected: list[str] = []
    selected: Path | None = None
    for raw_candidate in _libusb_candidates():
        candidate = raw_candidate
        try:
            if not candidate.is_file():
                continue
            candidate = candidate.resolve(strict=True)
            arches = _lipo_archs(candidate)
            if target not in arches:
                rejected.append(f"{candidate} ({', '.join(sorted(arches))})")
                continue
            selected = candidate
            break
        except (OSError, RuntimeError) as error:
            rejected.append(f"{candidate} ({error})")
    if selected is None:
        detail = f" Rejected candidates: {'; '.join(rejected)}." if rejected else ""
        raise RuntimeError(
            f"no {target} libusb-1.0 dylib found. Set MISP_LIBUSB to a matching library or install libusb at build time."
            + detail
        )

    destination_dir = Path(args.out).resolve()
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / "libusb-1.0.dylib"
    if selected.resolve() != destination.resolve():
        shutil.copy2(selected, destination)
    os.chmod(destination, 0o755)
    _run([
        "/usr/bin/install_name_tool",
        "-id",
        "@loader_path/libusb-1.0.dylib",
        str(destination),
    ])
    _run(["/usr/bin/codesign", "--force", "--sign", "-", str(destination)])
    print(destination)


def command_verify_arch(args: argparse.Namespace) -> None:
    target = _normalize_arch(args.arch)
    path = Path(args.path).resolve(strict=True)
    arches = _lipo_archs(path)
    if target not in arches:
        raise RuntimeError(
            f"{path} has architecture(s) {', '.join(sorted(arches))}, expected {target}"
        )
    print(f"architecture ok: {path.name} ({target})")


def command_write_entitlements(args: argparse.Namespace) -> None:
    target = Path(args.path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    temporary.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>com.apple.security.cs.disable-library-validation</key>
  <true/>
</dict>
</plist>
""",
        encoding="utf-8",
    )
    os.replace(temporary, target)


def _smoke_environment(work: Path) -> dict[str, str]:
    home = work / "home"
    temp = work / "tmp"
    home.mkdir(parents=True, exist_ok=True)
    temp.mkdir(parents=True, exist_ok=True)
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(home),
        "TMPDIR": str(temp),
        "LANG": "C",
        "LC_ALL": "C",
        "PYTHONUTF8": "1",
        "MISP_MACOS_LIBUSB_SELF_TEST": "1",
    }


def _smoke_document() -> dict[str, object]:
    return {
        "format": "misp-studio",
        "version": 2,
        "name": "offline-smoke",
        "device": {"model": "offline-smoke", "sourceSha256": "0" * 64},
        "modes": ["standard"],
        "configs": {},
        "topology": {
            "nodes": [
                {
                    "id": "smoke-node",
                    "type": "offline-test",
                    "protocolName": "Smoke",
                    "config": {},
                }
            ],
            "edges": [],
        },
    }


def command_smoke(args: argparse.Namespace) -> None:
    work = Path(args.work).resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    environment = _smoke_environment(work)
    temp = Path(environment["TMPDIR"])

    helper = Path(args.helper).resolve(strict=True)
    try:
        helper_result = subprocess.run(
            [str(helper), "--self-check"],
            cwd=temp,
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("hardware helper --self-check timed out") from error
    if helper_result.returncode != 0:
        raise RuntimeError(
            f"hardware helper --self-check failed ({helper_result.returncode}): "
            + (helper_result.stderr or helper_result.stdout).strip()
        )
    try:
        helper_report = json.loads(helper_result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"hardware helper self-check did not return JSON: {helper_result.stdout!r}") from error
    if helper_report.get("ok") is not True or int(helper_report.get("loaderSize", 0)) <= 0:
        raise RuntimeError(f"hardware helper self-check reported a failure: {helper_report!r}")

    worker = Path(args.worker).resolve(strict=True)
    project = work / "smoke-project.json"
    document = _smoke_document()
    requests = (
        {"op": "write_project", "payload": {"path": str(project), "document": document}},
        {"op": "read_project", "payload": {"path": str(project)}},
    )
    request_text = "".join(json.dumps(item, separators=(",", ":")) + "\n" for item in requests)
    try:
        worker_result = subprocess.run(
            [str(worker)],
            input=request_text,
            cwd=temp,
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("worker JSON smoke timed out") from error
    if worker_result.returncode != 0:
        raise RuntimeError(
            f"worker JSON smoke failed ({worker_result.returncode}): "
            + (worker_result.stderr or worker_result.stdout).strip()
        )
    lines = [line for line in worker_result.stdout.splitlines() if line.strip()]
    if len(lines) != 2:
        raise RuntimeError(f"worker JSON smoke expected two responses, got {len(lines)}: {worker_result.stdout!r}")
    try:
        responses = [json.loads(line) for line in lines]
    except json.JSONDecodeError as error:
        raise RuntimeError(f"worker JSON smoke returned malformed JSON: {worker_result.stdout!r}") from error
    if responses[0] != {"ok": True, "data": {"path": str(project)}}:
        raise RuntimeError(f"worker write_project smoke returned an unexpected response: {responses[0]!r}")
    if responses[1] != {"ok": True, "data": document}:
        raise RuntimeError(f"worker read_project smoke returned an unexpected response: {responses[1]!r}")
    if json.loads(project.read_text(encoding="utf-8")) != document:
        raise RuntimeError("worker smoke project round-trip changed the document")

    print("hardware helper self-check: ok")
    print(f"helper loader size: {helper_report['loaderSize']}")
    print("worker JSON write/read smoke: ok")
    print("bundled libusb self-test: ok")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="verify interpreter architecture and Python dependencies")
    check.add_argument("--arch", required=True)
    check.set_defaults(function=command_check)

    stage = commands.add_parser("stage-libusb", help="copy and normalize a matching libusb dylib")
    stage.add_argument("--arch", required=True)
    stage.add_argument("--out", required=True)
    stage.set_defaults(function=command_stage_libusb)

    verify = commands.add_parser("verify-arch", help="verify a Mach-O binary contains the expected architecture")
    verify.add_argument("--path", required=True)
    verify.add_argument("--arch", required=True)
    verify.set_defaults(function=command_verify_arch)

    entitlements = commands.add_parser("write-entitlements", help="write hardened-runtime entitlements for generated sidecars")
    entitlements.add_argument("--path", required=True)
    entitlements.set_defaults(function=command_write_entitlements)

    smoke = commands.add_parser("smoke", help="run offline helper self-check and worker JSON round-trip")
    smoke.add_argument("--worker", required=True)
    smoke.add_argument("--helper", required=True)
    smoke.add_argument("--work", required=True)
    smoke.set_defaults(function=command_smoke)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        args.function(args)
    except Exception as error:
        print(f"mac_packaging: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
