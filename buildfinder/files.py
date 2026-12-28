"""Writing files that several processes may read or write at the same time."""
from __future__ import annotations

import os
import time
from pathlib import Path


def patient(action):
    """Windows refuses a file for a moment while another process swaps it."""
    for _ in range(40):
        try:
            return action()
        except PermissionError:
            time.sleep(0.05)
    return action()


def swap_in(path: Path, text: str) -> None:
    """Never leaves a half-written file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8")
    try:
        patient(lambda: os.replace(temporary, path))
    finally:
        temporary.unlink(missing_ok=True)
