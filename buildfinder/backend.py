"""Finds the calculator to work with.

Normally that is Path of Building. ``BUILDFINDER_BACKEND=module:function`` swaps
in another one, which is how the tests run the whole program without it.
"""
from __future__ import annotations

import importlib
import os
from dataclasses import dataclass
from typing import Callable

from .gamedata import GameData
from .model import Build, Goal


class BackendMissing(RuntimeError):
    """There is no calculator on this PC."""


@dataclass
class Backend:
    data: GameData
    engines: list
    export: Callable[[Build, Goal], str]      # build -> import code


def workers() -> int:
    """A quarter of the processor, so that 75 % stay free for playing."""
    wanted = os.environ.get("BUILDFINDER_WORKERS", "")
    most = max(1, (os.cpu_count() or 4) // 4)
    return max(1, int(wanted)) if wanted.isdigit() else most


def load(count: int | None = None) -> Backend:
    module, _, name = (os.environ.get("BUILDFINDER_BACKEND") or "buildfinder.engine:backend").partition(":")
    return getattr(importlib.import_module(module), name)(count or workers())
