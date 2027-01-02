# Offline desktop packaging

Tauri 2 desktop shell (`studio/src-tauri`) wraps the existing Vite app in `studio/frontend` (dev server on 5173, packaged assets from `builds/frontend`). The shell exposes one command:

```ts
invoke('studio_request', { request: { op, payload } })
// -> { ok: true, data } | { ok: false, error }
```

Every request is forwarded to the Python worker over **stdin/stdout** as one JSON line (`{"op","payload"}`); the worker replies with one JSON line. No HTTP/WebSocket listener is opened. Each request spawns the worker once, writes the request, closes stdin, waits for one response line and captures stderr (120 s timeout, no console window on Windows). The worker is started with `PYTHONUTF8=1`.

## Operations

| op | payload | data |
| --- | --- | --- |
| `load_stream` | `{path}` | parsed `misp-studio` version 2 Document (full graph topology, `{kind, value}` configs for enabled kinds) |
| `validate` | `{document}` | `{valid: true, configs, references}` |
| `save_stream` | `{path, output, document}` | stream validation result + change summary; minimal field-patch into a copy, writes `output` atomically, refuses `output == source` and topology/ref changes |
| `read_project` | `{path}` | parsed + validated Document (single schema, `version: 2`, no defaults injected) |
| `write_project` | `{path, document}` | `{path}` (absolute normalized path) |
| `probe_speaker` | `{}` (no port/path accepted) | `{state, ports, info, error?}`; `state` is `ready`, `not_found`, `multiple`, `busy`, `silent` or `error` |
| `load_firmware` | `{path}` | `{document, source, baseline, streamPath}`; accepts `stream.bin` or a 2 MiB full backup (extracts the embedded stream read-only) |
| `extract_prepare` | `{outputDir}` | preflights USB/UBOOT state and creates a job directory with `job.json` |
| `extract_finish` | `{jobPath}` | verifies the saved 2 MiB image against the helper's SHA-256, then parses `stream.bin` and records the extracted tuning once per job |
| `sound_flash_prepare` | `{document}` | checks the device and stages a version 3 tuning request |
| `sound_flash_finish` | `{jobPath}` | independently rebuilds the target, checks captures and reports written/unchanged, USB restoration and snapshot status |
| `list_snapshots` / `load_snapshot` | `{}` / `{snapshotId}` | summaries / validated tuning and metadata |
| `job_progress` | `{jobPath}` | `{lines, done}` from the job's `progress.log` |
| `preview` | `{document, mode}` | full per-mode snapshot of all config-bound nodes in the Document over USB CDC: status (`applied`/`partial`/`failed`/`noop`), nodes/record/batch scope, skipped fields, device summary, error |

### Document model & persistence layering (version 2)

Studio uses **one single schema** (`version: 2`):

- `misp/profile.py` holds model/profile facts (Media pipeline `0x1408`, mode-index ↔ mode-id mapping, physical codec matching by `(descType, moduleUuid, size, configIndex)`) and the current **editing policy** (`ENABLED_EDIT_KINDS = ("eq", "vbass")`). It contains no node instance names.
- `misp/stream_model.py` builds graph nodes and links from section 0 (all non-null link endpoints, pipeline, source/target port, original link order) and section 2 (protocol names) — nodes without parameter blocks such as `SoundSplitter` (`0xd911:18`) are preserved instead of dropped. Configs come from physical parameter-block alias groups (`offset` + `size`): descriptors sharing a physical block reference one `configId`; separate blocks get separate `configId`s. File offsets/descriptors stay in an in-memory `SourceMap` returned alongside the Document, never inside user JSON.
- Nodes carry a stable instance `id` (`n-<uuid>-<subid>`) separate from `protocolName` (the section-2 name used on the wire). Each config entry is `{kind, value}`; top-level `vbass` is gone and VBass is referenced through `node.config` like EQs.
- [The device profile](../../misp/profile.py) defines editable Media kinds. Eq0, EQ74, EQ77 and VBass share blocks across modes. EQ75, EQ76 and EQ80 have separate blocks per mode. Eq0 aliases EQ6 and EQ17 outside Media.
- `misp/codecs.py` owns per-kind value validation, block decoding, minimal field patch (only changed fields are packed into a copy of the original block bytes; band `index`, header bytes, VBass reserved ints and unknown bytes are preserved, and explicit `q = 0.0` is written properly) and quantization-aware comparison. Persistent EQ200 blocks are fixed at 12 bands (200 bytes) in both Python and TypeScript validation (previously TS allowed 64 while Python required 12).
- `save_stream` verifies source SHA-256, rejects any change to topology or config-slot references (`topology_signature` mismatch → explicit error rather than silently dropping edits), never encodes unmodified blocks (unmodified load→save is byte-for-byte identical), patches changed physical blocks once, checks `StreamFile.validate()`, asserts every changed byte range falls inside declared config-block spans, and reloads to verify decoded values match requested quantized values. The shared encoder checks all decoded configurations. Topology edits are reserved in the schema but intentionally rejected by the persistence compiler for now.

### Live Preview (RAM-only, no elevation)

`misp/config_capabilities.py` is a configuration-kind capability registry (keyed by explicit `config["kind"]`, never inferred from field shape or node IDs) and `misp/preview.py` wraps `tools/cfg_tool_probe.py` (`frame`/`parse_reply`/`open_port`/`decode_basic_info`) unchanged. For the selected mode it expands every configuration referenced by `node.config[mode]`, using `node["protocolName"]` as the wire name and `config["value"]` as values:

- **EQ** sends two consecutive frames per node as documented in [live tuning](../../docs/live-tuning.md). The full stock project sends 12 EQ frames, 1 VBass, 2 Dynamic EQ, 8 MDRC and 5 Media controls per mode (28 total).
- **VBass** sends the five config fields and seven reserved integers (30) in a single frame.
- **unknown kinds**: skipped generically by `iter_document_configs` (and rejected by Document `validate` until registered in persistence codecs); persistence-only kinds without a live expander are skipped with a reason. Live Preview capability is independent from save/flash capability.

[Acoustic test results](../../docs/eq-tail-analysis.md) distinguish the EQ subset from the full project. A successful protocol reply alone cannot verify the sound.

### On-demand elevation (extract / flash)

The Tauri shell stays `asInvoker`; only extraction and flashing request administrator rights (one UAC prompt per operation). `run_hardware_job` in `studio/src-tauri/src/main.rs` launches the bundled `misp-hardware-helper.exe` via `ShellExecuteExW("runas")`; `read_job_progress` tails the restricted job directory. The helper accepts extraction jobs and version 3 document-only tuning jobs. It reads the connected device before building the target, verifies the resource layout, writes only changed sectors and logs the readback. The worker checks the result independently. Legacy plan and target-image jobs are rejected. UAC cancellation (`ERROR_CANCELLED`) is reported as a user cancellation and never retried automatically.

Offline build wrappers (`tools/build_stream_patch.py`, `tools/build_sector_patch.py`, `tools/build_tuning.py`) expose library functions while keeping their CLI output and artifact layout. Offline plan generation lives in `tools/offline_artifacts.py`. `misp/hardware_helper.py --self-check` verifies bundled helper imports/data without opening a device. The hardware helper and worker both bundle PyYAML (`requirements-worker.txt`); no PyInstaller build requires system Python on the target.

`probe_speaker` is a bounded read-only connection check: it only enumerates USB serial ports matching VID/PID `3654:4655` via `tools/cfg_tool_probe.py` `find_speaker_ports()`, opens at most the single matching port, sends only `QUERY_BASIC_INFO` (`0x400`), decodes with `decode_basic_info()`, stops after 1.2 s and always closes the port. It never accepts an arbitrary COM port and performs no RAM/flash/bootloader/mode/crypto operations. Runtime dependency: `studio/packaging/requirements-worker.txt` pins `pyserial==3.5`; `build-worker.ps1` installs it into the private `builds/overnight/pylib` if missing and bundles `serial.*` + `tools.cfg_tool_probe` hidden imports.

Project safety (`read_project` / `write_project` in `misp/worker.py`):

- Only absolute paths ending in `.json` (regular UTF-8 files, ≤ 16 MiB) are accepted; relative paths, ADS (`:`), trailing dots/spaces and non-`.json` files are rejected.
- Documents are validated before reading/writing against the single supported schema (`version: 2`, `{kind, value}` config entries referenced via `node.config`). No defaults are injected; top-level `vbass` fields and partial objects are rejected.
- Writes go to a fresh temp file in the destination directory, are owner-restricted (Windows DACL `D:P(A;;FA;;;<current user SID>)`, POSIX `0600`), flushed with `fsync`, then atomically `os.replace`d. Temp files are removed on failure.
- An existing destination is only overwritten if it already parses as a valid Studio project; non-project/invalid JSON files are never clobbered. Symlinks/directories are rejected.
- Native open/save uses `tauri-plugin-dialog`; dialog cancellation is handled in the frontend and never reaches the worker. Capabilities grant only `core:default`, `core:window:allow-close/destroy/set-title` and `dialog:default` (no fs/shell/http plugins).

## Build internals

See the [Studio guide](../README.md#从源码运行) for setup, development, packaging and releases on both platforms.

The build scripts set `TAURI_APP_PATH` and `TAURI_FRONTEND_PATH` for the sibling
`src-tauri` and `frontend` directories. Development builds launch
`MISP_PYTHON -m misp.worker` from the repository root (`MISP_ROOT`).

The macOS development and release builds share `studio/src-tauri/tauri.macos.conf.json`. To regenerate the icons on a Mac, run `swift studio/src-tauri/icons/macos/generate.swift` from the project root. The generator keeps the unmasked artwork in `icon.png` and renders the rounded, transparent `legacy.png`. Tauri uses this PNG and the matching multi-size `icon.icns`. Normal builds use the checked-in assets.

## Windows x64 prerequisites

Both Windows packages use the built-in serial and storage drivers. See [Windows hardware prerequisites](../../docs/flash-and-validation.md#windows-hardware-prerequisites).

## Private build toolchain

If the machine has VS 2022 MSVC `cl.exe`/`link.exe` but **no Windows SDK**, `build-desktop.ps1` sources `studio/packaging/msvc-env.ps1`, which uses the repo-local tools when present instead of requiring admin/global installs:

- Rust 1.100.1 (`stable-x86_64-pc-windows-msvc`) in `builds/overnight/rust` (`RUSTUP_HOME`/`CARGO_HOME`)
- xwin 0.10.0 SDK headers/libs in `builds/overnight/xwin-splat` (Microsoft NuGet SDK/CRT packages)
- `rc.exe`/`rcdll.dll` from Microsoft's `Microsoft.Windows.SDK.BuildTools` 10.0.26100.9457 NuGet in `builds/overnight/tools/sdkbuildtools`
- PyInstaller 6.22.3 in `builds/overnight/pylib` (`PYTHONPATH` for the build only)
- Generated linker wrapper `builds/overnight/tools/msvc-link.cmd` (invokes VS `link.exe` with the xwin `LIB`/`INCLUDE`)

`studio/packaging/prepare-build-tools.ps1` downloads/installs these privately into `builds/overnight` on a fresh machine. If a complete system Rust + MSVC + Windows SDK is installed, `msvc-env.ps1` uses that system SDK instead of xwin and leaves the linker unset. The xwin layout is flattened (`sdk/include/{um,ucrt,shared,winrt,cppwinrt}`, `sdk/lib/{um,ucrt}/x86_64`), because `xwin splat` is run with `--disable-symlinks` (symlink creation needs privileges). Linker warnings `LNK4099 ... .pdb not found` are harmless (xwin libs ship without PDBs).

First bundle downloads Tauri's NSIS tooling (`nsis-3.13`, `nsis_tauri_utils`) from GitHub into the user cache; no signing keys or updater keys are configured. `LOCALAPPDATA` is pointed at `builds/overnight/localappdata` during scripted builds so npm/Tauri caches stay repo-local where honored.

## What was actually verified (2026-12-23)

- Python: `tests/test_worker.py` 12 tests OK; `tests/test_misp_worker.py` 3 tests OK (firmware fixture supplied via environment).
- Frozen sidecar: copied alone to an empty temp dir, stripped Python env/PATH, ran `load_stream` → `write_project` → `read_project` → `save_stream` (~0.55 s each); unmodified stream output byte-identical; ACL check via `icacls` shows only the current user.
- Rust: `cargo test` 3 tests OK (envelope validation + real stdio forwarding of `validate`/`write_project`/`read_project`/error cases to the Python worker).
- Release: `build-desktop.ps1 -Mode release` built the NSIS installer (9.33 MiB); `installer.nsi` embeds `misp-worker.exe`. The raw `builds/tauri-target/release/misp-studio.exe` was launched with WebView2 remote debugging; from the loaded UI (Chinese, 89-node demo) `studio_request` verified `load_stream` (89 nodes + `vbass`), `write_project`, `read_project`, invalid-path rejection and unknown-op error through the real Tauri IPC + bundled sidecar.
- Not run: installing the NSIS installer, signing, actual `tauri dev` window (to avoid touching the other lane's live preview server/port 5173), hardware/USB/serial paths and Preview/刷入 (intentionally out of scope).

## Historical packaging checks (2026-12-23)

- `tests/test_firmware_studio.py` covers offline `load_firmware` + `build_flash` (still matches the verified EQ77 example target hash `623acfe3…` and sectors `0x119000`/`0x11b000` with the new minimal field-patch writer), job guarding, fake-runner extraction/flash success, tampered-capture rejection and helper rejection of changed plans.
- Model/persistence (`tests/test_worker.py`, `tests/test_misp_worker.py`): 7 Media EQ/VBass nodes editable with alias-derived sharing (Eq0/EQ74/EQ77/VBass shared, EQ75/EQ76/EQ80 split, 10 configs), splitter `0xd911:18` and all link endpoints preserved (141 nodes, 229 non-null links with pipeline/port/order), unmodified load→save byte-identical (0 changed bytes), explicit `q=0` writes, header/reserved/untouched float bytes preserved during patch, topology/edge/ref rewiring rejected on save, VBass range checks and no-defaults policy, source SHA mismatch and project file guards. Combined Python suite: **45 tests pass**.
- Frozen `misp-worker.exe` rebuilt (includes `misp.profile`, `misp.codecs`, `misp.stream_model`, `misp.preview`, `misp.config_capabilities`) and invoked directly for `load_firmware`, `validate`, `save_stream`, and `build_flash` with edits to EQ74 (shared), EQ75 BASS (split) and VBass (verified `True`, correct sector set), plus preview validation-error guard (no serial opened). Frozen `misp-hardware-helper.exe --self-check` still passes.
- Rust `cargo test` passes in debug (3 tests, including stdio `validate`/`write_project`/`read_project` with a `version: 2` Document against the Python worker) and release (2 envelope tests).
- Frontend `npm run build` / `tsc --noEmit` pass. Cross-language contract check: Python-generated stock Document JSON is validated by the frontend TypeScript `validateDocument` in Node, and `diffDocuments`/`createDemoProject` produce expected shared/split/VBass diffs and reject invalid inputs.
- Preview (`tests/test_preview.py`): full Document config expansion (all 6 Media EQ 0x9 header + 0xA full 12-record sync + VBass, 28 records/single frames), independent wire decode of EQ77 49/229-byte frames, all 12 records, preserved bypass/global_gain/count, tail edit/restore, multi-node adjacency/order, legacy missing-bypass skip warnings, documented 2-record merge helper byte-for-byte match, recorded VBass live frame vector match, fake serial device apply and ACK, partial ER/no-reply/failure counting, merge/non-merge device behavior, preview log eqSegmentCounts=12, `protocolName` vs stable `id` separation proof, unregistered-kind skip at expander level, connection errors and worker dispatch all pass offline. On 2027-01-01 the EQ-only production `preview.run_preview` path was additionally exercised on hardware (stock, EQ77 HP45→50, restore and final-restore; 12/12 frames ACK each, 48 tuning frames total; raw logs in local ignored `builds/sweep/mac100/studioeq_20270101_115603`). Three later full-Document production Preview attempts only ran stock/final stock (6 probes + 168 stock frames ACKed) but failed the `sync-pre` acoustic guard before edited send; full-Document acoustic transparency is not accepted, and hardware experiments are paused.
- **Not run in this 2026-12-23 packaging pass**: real UAC elevation, USB/IP switch, UBOOT backup, flash erase/write/readback, post-reset normal-mode recovery, and live Preview/audible checks at that time. The wrapper invokes the previously verified CLI/protocol helpers unchanged; later 2027-01-01 hardware results are recorded in [eq-tail-analysis.md](../../docs/eq-tail-analysis.md).
