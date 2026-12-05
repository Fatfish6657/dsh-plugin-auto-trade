"""OS-released singleton file lock; a crash never leaves a stale lock owner."""

from __future__ import annotations

import os
from pathlib import Path


class RuntimeLock:
    """Non-blocking cross-process advisory lock using OS file descriptors."""

    def __init__(self, path):
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.file = target.open("a+b")
        self.file.seek(0, 2)
        if self.file.tell() == 0:
            self.file.write(b"0")
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.file.close()
            raise RuntimeError("runtime_already_running") from None

    def close(self):
        self.file.close()
