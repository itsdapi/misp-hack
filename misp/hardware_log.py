"""Line-oriented local timestamps for both hardware job types."""
from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path
from typing import TextIO


def message_text(line: str) -> str:
    """Keep result errors readable and support older, untimed progress logs."""
    return re.sub(r"^\[\d{2}:\d{2}:\d{2}\.\d{3}\] ", "", line)


class ProgressLog(io.TextIOBase):
    """Stamp each line once, even when print writes its arguments separately."""

    def __init__(self, path: Path, mode: str = "a"):
        self._file = path.open(mode, encoding="utf-8", newline="\n", buffering=1)
        self._line_start = True

    def write(self, text: str) -> int:
        for part in text.splitlines(keepends=True):
            if self._line_start:
                stamp = datetime.now().time().isoformat(timespec="milliseconds")
                self._file.write(f"[{stamp}] ")
            self._file.write(part)
            self._line_start = part.endswith("\n")
        return len(text)

    def flush(self) -> None:
        self._file.flush()

    def close(self) -> None:
        if not self.closed:
            try:
                super().close()
            finally:
                self._file.close()


class Tee(io.TextIOBase):
    """Tee lines to ``progress`` (flushed per line) and an optional console stream."""

    def __init__(self, progress: TextIO, console: TextIO | None = None):
        self._progress = progress
        self._console = console
        self._buf = ""

    def write(self, text: str) -> int:
        if not text:
            return 0
        if self._console is not None:
            try:
                self._console.write(text)
            except Exception:
                pass
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._progress.write(line + "\n")
            self._progress.flush()
        return len(text)

    def flush(self) -> None:
        if self._progress.closed:
            return
        if self._buf:
            self._progress.write(self._buf + "\n")
            self._buf = ""
        self._progress.flush()
        if self._console is not None:
            try:
                self._console.flush()
            except Exception:
                pass
