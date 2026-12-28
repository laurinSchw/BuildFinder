"""Runs Lua inside this process with the LuaJIT that Path of Building ships.

One process holds one Lua world. LuaJIT may only use the lowest 2 GB of a
process, so several worlds need several processes.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

GLOBALS = -10002
MULTRET = -1


class LuaError(RuntimeError):
    pass


class Lua:
    def __init__(self, runtime: Path):
        # keep the handle, Windows forgets the folder when it is collected
        self._folder = os.add_dll_directory(str(runtime))
        dll = ctypes.CDLL(str(runtime / "lua51.dll"))
        P, I, S, Z = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t
        for name, result, arguments in (
            ("luaL_newstate", P, []), ("luaL_openlibs", None, [P]), ("lua_close", None, [P]),
            ("luaL_loadbuffer", I, [P, S, Z, S]), ("lua_pcall", I, [P, I, I, I]),
            ("lua_tolstring", P, [P, I, ctypes.POINTER(Z)]), ("lua_settop", None, [P, I]),
            ("lua_gettop", I, [P]), ("lua_getfield", None, [P, I, S]),
            ("lua_pushlstring", None, [P, S, Z]),
        ):
            function = getattr(dll, name)
            function.restype, function.argtypes = result, arguments
        self._dll = dll
        self._state = dll.luaL_newstate()
        if not self._state:
            raise LuaError("could not start Lua")
        dll.luaL_openlibs(self._state)

    def _text(self, index: int) -> str:
        size = ctypes.c_size_t()
        pointer = self._dll.lua_tolstring(self._state, index, ctypes.byref(size))
        return ctypes.string_at(pointer, size.value).decode("utf-8", "replace") if pointer else ""

    def _finish(self, arguments: int) -> str:
        """Call what lies on the stack and return its first result as text."""
        if self._dll.lua_pcall(self._state, arguments, MULTRET, 0):
            message = self._text(-1)
            self._dll.lua_settop(self._state, 0)
            raise LuaError(message or "unknown Lua error")
        text = self._text(1) if self._dll.lua_gettop(self._state) else ""
        self._dll.lua_settop(self._state, 0)
        return text

    def run(self, code: str, name: str = "code") -> str:
        raw = code.encode("utf-8")
        if self._dll.luaL_loadbuffer(self._state, raw, len(raw), f"@{name}".encode()):
            message = self._text(-1)
            self._dll.lua_settop(self._state, 0)
            raise LuaError(message)
        return self._finish(0)

    def call(self, function: str, *arguments: str) -> str:
        """Call a global Lua function with texts."""
        self._dll.lua_getfield(self._state, GLOBALS, function.encode())
        for argument in arguments:
            raw = argument.encode("utf-8")
            self._dll.lua_pushlstring(self._state, raw, len(raw))
        return self._finish(len(arguments))

    def close(self) -> None:
        if self._state:
            self._dll.lua_close(self._state)
            self._state = None
