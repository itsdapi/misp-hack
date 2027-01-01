"""Store a launcher result in the standard hardware job format."""
import json
import os
from pathlib import Path
import sys
import time


def save_result(log: Path, code: int, title: str) -> None:
    with log.open('rb') as stream:
        stream.seek(max(0, log.stat().st_size - 8192))
        detail = stream.read().decode(errors='replace').strip()[-1200:]
    result = dict(op=title, success=code == 0, exitCode=code,
                  status='completed' if not code else 'failed',
                  error=(detail or f'Exit {code}') if code else None,
                  finishedAt=time.time())
    temp = log.with_name('.result.tmp')
    temp.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, log.with_name('result.json'))


if __name__ == '__main__':
    save_result(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
