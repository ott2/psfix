"""Explain why a font may stay a bitmap, from a table shipped with psfix.

The table (``explanations.toml``) has notes on particular fonts (by TFM
name glob: Metafont-only fonts, fonts not in TeX Live and where they
came from) and on situations psfix detects (zero escapements, escapements
that fit no font, no Type 1 version, a font dvips named that is not
installed).  The report and the starter map show them beside the font.
"""

from __future__ import annotations

import fnmatch
import functools
import tomllib
from pathlib import Path

from . import render

TABLE = Path(__file__).with_name("explanations.toml")


@functools.cache
def table() -> dict:
    with TABLE.open("rb") as f:
        data = tomllib.load(f)
    return {"font": data.get("font", []),
            "situation": {s["key"]: s["note"] for s in data.get("situation", [])}}


def font_note(name: str) -> str | None:
    for entry in table()["font"]:
        if any(fnmatch.fnmatchcase(name, pat) for pat in entry["match"]):
            return entry["note"]
    return None


def has_type1(name: str) -> bool:
    """Whether the PDF can use a Type 1 version of TFM ``name``."""
    try:
        return name in render.font_map() or render.find_pfb(name) is not None
    except ValueError:
        return False


def notes(n) -> list[str]:
    """Notes for one ``naming.Naming``: font notes first, then situations."""
    out: list[str] = []
    names = [x for x in (n.missing, n.font.comment.tfm if n.font.comment else "",
                         n.cand.name if n.cand else "") if x]
    for name in dict.fromkeys(names):
        note = font_note(name)
        if note and note not in out:
            out.append(note)
    sit = table()["situation"]
    if n.missing:
        out.append(sit["not-installed"])
    if "every escapement is 0" in n.reason:
        out.append(sit["zero-escapements"])
    elif "the escapements fit no font" in n.reason:
        out.append(sit["escapements-fit-nothing"])
    specific = bool(out) and not n.missing        # a note on the named font itself
    if (n.cand is not None and n.status in ("sure", "weak") and not specific
            and not has_type1(n.cand.name)):
        out.append(sit["no-type1"])
    return out
