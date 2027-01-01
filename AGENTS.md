# Agent Guidelines

## Releases and Versioning

- The git tag is the only source of truth for the release version. Tags use the `X.Y.Z-alpha` style (for example `0.5.0-alpha`).
- Never bump version numbers in tracked repo files (`package.json`, `package-lock.json`, `Cargo.toml`, `Cargo.lock`, `tauri.conf.json`, etc.). Keep them at `0.0.1` in every commit.
- CI injects the release version from the tag into the build:
  - `MISP_STUDIO_VERSION` — tag name (falls back to `0.0.1` for non-tag builds)
  - `MISP_STUDIO_COMMIT` — commit hash (shortened to 7 characters for display)
- The frontend reads these through Vite `define` (`__APP_VERSION__`, `__APP_COMMIT__`) in `studio/frontend/vite.config.ts` and shows the version in the Studio status bar; hovering shows the commit hash.
- Tauri bundle metadata receives the same version through a generated config override passed with `--config`.
- To cut a release, just create and push the tag. Do not commit a version bump beforehand.

## Documentation

- Write all project documentation in English.
- Document results, conclusions and how-to steps only. Do not include experiment logs, intermediate progress, personal details, local machine paths, or environment-specific troubleshooting history.
- Prefer concise tables and short bullets. Remove duplicated content and link to the canonical document instead.
- Keep `docs/` focused on outcomes that readers can act on; trim anything that does not help them understand or use the project.

## Proprietary Firmware

- Never commit vendor firmware dumps, extracted firmware files, unpacked resources, or stock stream fixtures. Users supply their own backup from a device they own.
- Tools must require an explicit firmware or stream path argument. Do not hardcode defaults under `reference/`.
- Firmware-dependent tests use `MISP_TEST_STREAM` or `MISP_TEST_FIRMWARE` via `tests/fixtures.py` and skip when unset. Tests that can run from `studio/frontend/src/lib/demo-stock.json` should use it instead.
