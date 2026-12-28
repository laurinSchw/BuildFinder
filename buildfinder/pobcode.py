"""Path of Building import codes: zlib + url-safe base64 around XML."""
from __future__ import annotations

import base64
import binascii
import re
import zlib
import xml.etree.ElementTree as ET

MAX_XML = 8_000_000  # a build is about 50 kB, anything huge is not a build


class BadCode(ValueError):
    pass


def encode(xml: str) -> str:
    raw = zlib.compress(xml.encode("utf-8"), 9)
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode(code: str) -> str:
    code = re.sub(r"\s", "", code)
    try:
        raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))
        stream = zlib.decompressobj()
        xml = stream.decompress(raw, MAX_XML)
    except (binascii.Error, ValueError, zlib.error) as error:
        raise BadCode(f"not an import code: {error}") from None
    if not stream.eof:
        raise BadCode("import code is cut off or far too large")
    return xml.decode("utf-8", "replace")


def parse(xml: str) -> ET.Element:
    # Builds come from strangers. A DTD could blow up memory, builds have none.
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise BadCode("unexpected document type in build")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as error:
        raise BadCode(f"broken build: {error}") from None
    if root.tag not in ("PathOfBuilding2", "PathOfBuilding"):
        raise BadCode(f"not a build but <{root.tag}>")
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
