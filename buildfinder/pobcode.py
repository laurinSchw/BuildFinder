"""Path of Building import codes: zlib + url-safe base64 around XML."""
from __future__ import annotations

import base64
import binascii
import re
import zlib
import xml.etree.ElementTree as ET

MAX_XML = 8_000_000  # a build is about 50 kB, anything huge is not a build
HOW = ("In Path of Building 2, open your build, go to Import/Export Build, click Generate and Copy, "
       "and paste that long text here.")


class BadCode(ValueError):
    """The message is for the person who pasted the text."""


def encode(xml: str) -> str:
    raw = zlib.compress(xml.encode("utf-8"), 9)
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode(code: str) -> str:
    code = re.sub(r"\s", "", code)
    if not code:
        raise BadCode(f"There is nothing to read. {HOW}")
    if re.match(r"(https?:|www\.)|[\w-]+(\.[\w-]+)+/", code, re.I):
        raise BadCode(f"This is a link, not an import code. Open it and copy the code from there. Or: {HOW}")
    try:
        raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))
        stream = zlib.decompressobj()
        xml = stream.decompress(raw, MAX_XML)
    except (binascii.Error, ValueError, zlib.error) as error:
        raise BadCode(f"This is not an import code. {HOW}") from error
    if not stream.eof:
        raise BadCode("This import code is cut off or far too large. Please copy it again, from its first to its last letter.")
    return xml.decode("utf-8", "replace")


def parse(xml: str) -> ET.Element:
    # Builds come from strangers. A DTD could blow up memory, builds have none.
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise BadCode("This is not a saved build: Path of Building never writes a document type.")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as error:
        raise BadCode(f"This saved build is damaged ({error}).") from error
    if root.tag == "PathOfBuilding":
        raise BadCode("This build is for the first Path of Exile, not for Path of Exile 2.")
    if root.tag != "PathOfBuilding2":
        raise BadCode(f"This is not a saved build. {HOW}")
    return root


def stats(root: ET.Element) -> dict[str, float]:
    """The numbers Path of Building wrote into a saved build."""
    result = {}
    for stat in root.iterfind("Build/PlayerStat"):
        try:
            result[stat.get("stat")] = float(stat.get("value"))
        except (TypeError, ValueError):
            continue
    return result
