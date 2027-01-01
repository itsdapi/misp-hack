import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from misp.log_export import latest_hardware_result
from tools.hardware.task_result import save_result


class HardwareResultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for context in (patch.object(Path, 'home', return_value=self.root),
                        patch.dict(os.environ, MISP_FLASH_WORK_DIR=str(self.root))):
            context.start()
            self.addCleanup(context.stop)

    def test_no_results(self):
        self.assertEqual(latest_hardware_result(), {'available': False})

    def test_latest_completed_job(self):
        job = self.root / 'jobs/test/result.json'
        job.parent.mkdir(parents=True)
        job.write_text(json.dumps(dict(op='sound_flash', success=True, status='written')))
        self.assertEqual(latest_hardware_result()['exitCode'], 0)
        log = self.root / 'jobs/task.test/progress.log'
        log.parent.mkdir(parents=True)
        log.write_text('USB disconnected')
        save_result(log, 7, 'backup.command')
        os.utime(job, (1, 1))
        result = latest_hardware_result()
        self.assertEqual(result['exitCode'], 7)
        self.assertEqual(result['detail'], 'USB disconnected')
        save_result(log, 0, 'backup.command')
        self.assertEqual(latest_hardware_result()['exitCode'], 0)
