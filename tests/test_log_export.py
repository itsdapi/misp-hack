from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from misp.log_export import export_logs


class ExportLogsTests(unittest.TestCase):
    def test_exports_available_logs_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_data = root / "local.misp.studio"
            misp_data = root / "MISPStudio"
            job_dir = misp_data / "flash-work" / "jobs" / "job-abc"
            app_data.mkdir(parents=True)
            job_dir.mkdir(parents=True)
            (app_data / "desktop.log").write_bytes(b'{"action":"preview"}\n')
            (app_data / "desktop.previous.log").write_text("old\n", encoding="utf-8")
            (misp_data / "client.log").write_text("client\n", encoding="utf-8")
            (job_dir / "progress.log").write_text("PASS\n", encoding="utf-8")
            (job_dir / "result.json").write_text('{"status":"written"}', encoding="utf-8")
            (job_dir / "target.bin").write_bytes(b"binary-not-exported")
            output = root / "logs.zip"

            result = export_logs(
                output,
                app_data_dir=app_data,
                misp_data_dir=misp_data,
            )

            self.assertEqual(result["path"], str(output))
            self.assertEqual(result["fileCount"], 5)
            self.assertEqual(result["size"], output.stat().st_size)
            with zipfile.ZipFile(output) as archive:
                names = sorted(archive.namelist())
                self.assertEqual(
                    names,
                    [
                        "desktop/client.log",
                        "desktop/desktop.log",
                        "desktop/desktop.previous.log",
                        "export-info.json",
                        "hardware/jobs/job-abc/progress.log",
                        "hardware/jobs/job-abc/result.json",
                    ],
                )
                manifest = json.loads(archive.read("export-info.json").decode("utf-8"))
                self.assertEqual(len(manifest["files"]), 5)
                self.assertEqual(archive.read("desktop/desktop.log"), b'{"action":"preview"}\n')

    def test_creates_archive_even_when_no_logs_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "logs.zip"
            result = export_logs(
                output,
                app_data_dir=root / "app",
                misp_data_dir=root / "misp",
            )
            self.assertEqual(result["fileCount"], 0)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(archive.namelist(), ["export-info.json"])

    def test_rejects_missing_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                export_logs(
                    root / "missing" / "logs.zip",
                    app_data_dir=root,
                    misp_data_dir=root,
                )


if __name__ == "__main__":
    unittest.main()
