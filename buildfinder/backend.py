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
from .realism import Facts


class BackendMissing(RuntimeError):
    """There is no calculator on this PC."""


@dataclass
class Backend:
    data: GameData
    engines: list
    export: Callable[[Build, Goal], str]      # build -> import code
    picture: Callable[[str | None], str] | None = None      # import code -> JSON for the page, None -> the tree
    # import code, goal, skill (and Build.army if there is one) -> what it gives
    reimport: Callable[..., Facts] | None = None
    leagues: Callable[[], list[str]] = list     # names of the leagues that have prices of their own


def workers() -> int:
    """A quarter of the processor, so that 75 % stay free for playing."""
    wanted = os.environ.get("BUILDFINDER_WORKERS", "")
    most = max(1, (os.cpu_count() or 4) // 4)
    return max(1, int(wanted)) if wanted.isdigit() else most


def load(count: int | None = None, league: str = "") -> Backend:
    """With the prices of one league, or of the current softcore one."""
    module, _, name = (os.environ.get("BUILDFINDER_BACKEND") or "buildfinder.engine:backend").partition(":")
    return getattr(importlib.import_module(module), name)(count or workers(), **({"league": league} if league else {}))
