"""Offline artifact generation for development. No Studio hardware entry points."""
import json
import os
import re
import secrets
import shutil
from pathlib import Path
from typing import Any

from misp.firmware import _absolute_dir, _absolute_file, _sha256
from misp.worker import load_stream, normalize_document, save_stream, validate
from tools.build_tuning import IMAGE_SIZE, SECTOR_SIZE, build_tuning_artifacts, extract_stock_stream_bytes
from tools.firmware_layout import validate_change_scope

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_name(name: Any) -> str:
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    cleaned = _SAFE_NAME.sub("_", name.strip()).strip("._-")
    if not cleaned:
        cleaned = "firmware"
    return cleaned[:64]


def validate_plan_files(plan_path: Any) -> dict[str, Any]:
    """Re-validate a flash plan and its artifacts without touching hardware."""
    plan_file = _absolute_file(plan_path, "flash plan")
    try:
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"invalid flash plan JSON: {error}") from None
    if not isinstance(plan, dict):
        raise ValueError("flash plan must be a JSON object")
    for key in ("baseline", "target", "baseline_sha256", "target_sha256", "offsets"):
        if key not in plan:
            raise ValueError(f"flash plan missing {key}")
    baseline_path = _absolute_file(str((plan_file.parent / str(plan["baseline"])).resolve()), "plan baseline")
    target_path = _absolute_file(str((plan_file.parent / str(plan["target"])).resolve()), "plan target")
    baseline = baseline_path.read_bytes()
    target = target_path.read_bytes()
    if len(baseline) != IMAGE_SIZE or len(target) != IMAGE_SIZE:
        raise ValueError("baseline and target images must each be 2 MiB")
    if _sha256(baseline) != plan["baseline_sha256"] or _sha256(target) != plan["target_sha256"]:
        raise ValueError("plan image hashes do not match its baseline/target files")
    baseline_info, _target_info = validate_change_scope(baseline, target)
    layout = baseline_info.layout
    offsets = plan["offsets"]
    if not isinstance(offsets, list) or not offsets:
        raise ValueError("plan contains no changed sectors")
    actual: list[int] = []
    for offset in range(0, IMAGE_SIZE, SECTOR_SIZE):
        if baseline[offset:offset + SECTOR_SIZE] != target[offset:offset + SECTOR_SIZE]:
            actual.append(offset)
    if offsets != actual:
        raise ValueError("plan offsets do not match the actual image differences")
    manifest_path = plan_file.with_name(plan_file.name.replace("_flash_plan.json", "_manifest.json"))
    manifest = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"invalid sector manifest: {error}") from None
        if not isinstance(manifest, list) or [entry.get("offset") for entry in manifest] != offsets:
            raise ValueError("sector manifest does not match plan offsets")
        for entry in manifest:
            if entry.get("sha256") != _sha256(target[entry["offset"]:entry["offset"] + SECTOR_SIZE]):
                raise ValueError("sector manifest hash mismatch")
    return {
        "plan": plan,
        "planPath": str(plan_file),
        "planSha256": _sha256(plan_file.read_bytes()),
        "baselinePath": str(baseline_path),
        "baselineSha256": plan["baseline_sha256"],
        "targetPath": str(target_path),
        "targetSha256": plan["target_sha256"],
        "offsets": offsets,
        "layout": layout.name,
        "allowedChangeStart": layout.change_start,
        "allowedChangeEnd": layout.change_end,
        "manifestPath": str(manifest_path) if manifest_path.is_file() else None,
    }


def _unique_artifact_dir(parent: Path, name: str) -> Path:
    for _ in range(8):
        candidate = parent / f"misp-flash-{name}-{secrets.token_hex(4)}"
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            return candidate
        except FileExistsError:
            continue
    raise ValueError("unable to allocate a new artifact directory")


def build_flash(
    baseline_path: Any,
    document: Any,
    output_dir: Any,
    name: Any = None,
) -> dict[str, Any]:
    """Build verified flash artifacts from a 2 MiB baseline and a Document."""
    baseline = _absolute_file(baseline_path, "baseline")
    raw = baseline.read_bytes()
    if len(raw) != IMAGE_SIZE:
        raise ValueError("baseline firmware must be a 2 MiB full image")
    parent = _absolute_dir(output_dir, "output")
    doc = normalize_document(document)
    validate(doc)
    stock_stream = extract_stock_stream_bytes(raw)
    stream_sha = _sha256(stock_stream)
    if doc["device"]["sourceSha256"] != stream_sha:
        raise ValueError("baseline firmware does not match the document source SHA-256")
    safe_name = sanitize_name(name if name is not None else doc.get("name", "firmware"))
    artifact_dir = _unique_artifact_dir(parent, safe_name)

    # Keep the exact baseline image inside the artifact directory so the plan
    # is self-contained and stays valid if the original backup is moved.
    baseline_copy = artifact_dir / f"{safe_name}_baseline.bin"
    baseline_copy.write_bytes(raw)
    baseline_stream_path = artifact_dir / f"{safe_name}_baseline_stream.bin"
    baseline_stream_path.write_bytes(stock_stream)
    patched_stream_path = artifact_dir / f"{safe_name}_stream.bin"
    save_stream(str(baseline_stream_path), str(patched_stream_path), doc)
    patched_stream = patched_stream_path.read_bytes()

    try:
        report = build_tuning_artifacts(raw, baseline_copy, patched_stream, safe_name, artifact_dir)
    except ValueError as error:
        shutil.rmtree(artifact_dir, ignore_errors=True)
        raise ValueError(str(error)) from None
    if not report["roundtrip"]:
        shutil.rmtree(artifact_dir, ignore_errors=True)
        raise ValueError("round-trip verification failed for the built image")

    plan_path = Path(report["planPath"])
    target_path = Path(report["fullImage"]["path"])
    # Re-verify all files on disk exactly as the hardware helper will see them.
    try:
        verified = validate_plan_files(plan_path)
        manifest = report["manifest"]
        target_bytes = target_path.read_bytes()
        baseline_bytes = baseline_copy.read_bytes()
        if len(manifest) != len(verified["offsets"]):
            raise ValueError("manifest sector count mismatch")
        for entry in manifest:
            offset = entry["offset"]
            if entry["sha256"] != _sha256(target_bytes[offset:offset + SECTOR_SIZE]):
                raise ValueError("sector file hash does not match target image")
            sector_file = Path(entry["file"])
            if not sector_file.is_file() or sector_file.read_bytes() != target_bytes[offset:offset + SECTOR_SIZE]:
                raise ValueError("sector file content does not match target image")
        if _sha256(baseline_bytes) != _sha256(raw):
            raise ValueError("baseline image changed during build")
        # Reload the patched stream and confirm structure and config semantics.
        reloaded = load_stream(str(patched_stream_path))
        validate(reloaded)
        from misp import codecs

        for cid, entry in doc["configs"].items():
            reloaded_entry = reloaded["configs"].get(cid)
            if not reloaded_entry or reloaded_entry["kind"] != entry["kind"]:
                raise ValueError(f"reloaded stream missing config {cid}")
            if not codecs.values_match(entry["kind"], reloaded_entry["value"], entry["value"]):
                raise ValueError(f"reloaded config values do not match requested values for {cid}")
    except ValueError:
        shutil.rmtree(artifact_dir, ignore_errors=True)
        raise

    # Confirm build_stream_patch/build_sector_patch artifacts are internally consistent.
    if not pathlib_equals(Path(verified["planPath"]), plan_path):
        shutil.rmtree(artifact_dir, ignore_errors=True)
        raise ValueError("flash plan path mismatch")

    sectors = [
        {
            "sector": entry["sector"],
            "offset": entry["offset"],
            "changedBytes": entry["changed_bytes"],
            "sha256": entry["sha256"],
            "file": entry["file"],
        }
        for entry in manifest
    ]
    return {
        "name": safe_name,
        "artifactDir": str(artifact_dir),
        "planPath": str(plan_path),
        "planSha256": verified["planSha256"],
        "manifestPath": verified["manifestPath"],
        "baseline": {
            "path": str(baseline_copy),
            "originalPath": str(baseline),
            "size": len(raw),
            "sha256": _sha256(raw),
            "streamSha256": stream_sha,
        },
        "target": {
            "path": str(target_path),
            "size": len(target_bytes),
            "sha256": _sha256(target_bytes),
        },
        "stream": {
            "path": str(patched_stream_path),
            "size": len(patched_stream),
            "sha256": report["patchedStream"]["sha256"],
            "changedBytes": report["patchedStream"]["changedBytes"],
            "sectors": report["patchedStream"]["sectors"],
        },
        "sectors": sectors,
        "changedBytes": report["fullImage"]["changedBytes"],
        "roundtrip": report["roundtrip"],
        "verified": True,
    }


def pathlib_equals(left: Path, right: Path) -> bool:
    try:
        return os.path.normcase(str(left.resolve())) == os.path.normcase(str(right.resolve()))
    except OSError:
        return False
