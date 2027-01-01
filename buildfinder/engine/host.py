"""Worker process: one Path of Building without a window, driven over pipes.

Each request is a line "command length" followed by that many bytes, each
answer a line "ok|error length" followed by the bytes.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .lua import Lua, LuaError

START = '''
package.path = "../runtime/lua/?.lua;../runtime/lua/?/init.lua;" .. package.path
package.cpath = "../runtime/?.dll;" .. package.cpath
arg = {}
print = function() end
io.read = function() return nil end      -- nobody can answer a question here
os.execute, os.remove, os.rename, io.popen = nil, nil, nil, nil
local open = io.open                      -- PoB may read its files but never write
io.open = function(name, mode)
	if mode and mode:match("[wa+]") then return nil, "read only" end
	return open(name, mode)
end
'''


def boot(pob: Path) -> Lua:
    os.chdir(pob / "src")
    lua = Lua(pob / "runtime")
    lua.run(START, "start")
    lua.run('dofile("HeadlessWrapper.lua")', "wrapper")
    if lua.run("return __mainObject__.promptMsg or ''"):
        raise LuaError(lua.run("return __mainObject__.promptMsg"))
    lua.run("newBuild()", "new build")
    for part in ("ascended.lua", "reach.lua", "bridge.lua"):
        lua.run(Path(__file__).with_name(part).read_text(encoding="utf-8"), part)
    return lua


def main() -> None:
    source, sink = sys.stdin.buffer, os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)                          # stray prints must not end up in the answers

    def answer(state: str, text: str) -> None:
        raw = text.encode("utf-8")
        sink.write(f"{state} {len(raw)}\n".encode() + raw)
        sink.flush()

    try:
        lua = boot(Path(sys.argv[1]))
    except Exception as error:
        answer("error", str(error))
        return
    answer("ok", "ready")
    while True:
        head = source.readline().split()
        if not head:
            return
        text = source.read(int(head[1])).decode("utf-8")
        try:
            if head[0] == b"xml":
                enemy, _, xml = text.partition("\n")
                answer("ok", lua.call("bf_measure_xml", xml, enemy))
            else:
                answer("ok", lua.call(f"bf_{head[0].decode()}", *([text] if text else [])))
        except LuaError as error:
            answer("error", str(error))


if __name__ == "__main__":
    main()
