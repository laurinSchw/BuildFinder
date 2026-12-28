"""A finished build as Path of Building shows it, for the page.

Runs in a process of its own: ``python -m buildfinder.engine.view out.json``
writes the passive tree, with an import code on the standard input the build.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from .. import pobcode
from ..files import swap_in


def picture(pob: Path, code: str | None) -> str:
    """JSON of the whole passive tree, or of the build behind an import code."""
    from . import HOME, LOW

    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "out.json"
        done = subprocess.run([sys.executable, "-m", "buildfinder.engine.view", str(pob), str(out)], cwd=HOME,
                              input=code or "", text=True, capture_output=True, timeout=120, creationflags=LOW)
        if done.returncode or not out.is_file():
            raise RuntimeError("Path of Building could not show this build: " + done.stderr.strip()[-300:])
        return out.read_text(encoding="utf-8")


def main(pob: str, out: str) -> None:
    from .host import boot

    code, out = sys.stdin.read().strip(), Path(out).resolve()
    here = Path(__file__).parent
    lua = boot(Path(pob).resolve())
    lua.run((here / "view.lua").read_text(encoding="utf-8"), "view.lua")
    swap_in(out, lua.call("bf_view", pobcode.decode(code)) if code else lua.call("bf_tree"))


if __name__ == "__main__":
    main(*sys.argv[1:])
