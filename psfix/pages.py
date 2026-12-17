"""Put the pages of a dvips file in reading order.

``dvips -r`` writes the pages last first (so that they come off a face-up
printer in order), and a PDF made from such a file reads backwards.
dvips marks it in the header with an order of -1:

    %%Pages: 13 -1

That is the signal used here.  ``%%PageOrder: Descend`` is not: dvips
5.60 wrote it into files whose pages ascend (with ``%%Pages: 10 0``).

Each dvips page is self-contained (``bop`` ... ``eop``, inside save and
restore), from its ``%%Page:`` line to the next one or to ``%%Trailer``,
so the pages can be moved as blocks.  ``%%Page:`` lines inside embedded
figures are not page boundaries.  Files split into dvips sections (which
load fonts between pages) are left alone.
"""

from __future__ import annotations

import re

from . import dvips

_PAGES = re.compile(rb"^%%Pages:[ \t]*(\d+)[ \t]+-1[ \t]*(?=\r?\n)", re.M)
_PAGE_ORDER = re.compile(rb"^%%PageOrder:[ \t]*Descend", re.M)
_PAGE = re.compile(rb"^%%Page:[ \t]*(\S+)[ \t]+(\d+)", re.M)
_TRAILER = re.compile(rb"^%%Trailer", re.M)


def reversed_order(data: bytes) -> bool:
    """Whether dvips wrote the pages last first (``%%Pages: N -1`` in the header)."""
    end = data.find(b"%%EndComments")
    return _PAGES.search(data, 0, end if end > 0 else 4096) is not None


def _page_starts(data: bytes) -> list[int]:
    docs = [(a, b) for a, b, name in dvips._scopes(data) if name.startswith("doc")]
    return [m.start() for m in _PAGE.finditer(data)
            if not any(a <= m.start() < b for a, b in docs)]


def count(data: bytes) -> int:
    """The number of pages: the ``%%Page:`` lines outside embedded figures."""
    return len(_page_starts(data))


class OrderError(ValueError):
    pass


def ascending(data: bytes) -> bytes:
    """``data`` with its pages in reverse of the file's order, renumbered,
    and the header saying so.  Raises OrderError if the pages cannot be
    found as blocks."""
    if any(name.startswith("sec") for *_, name in dvips._scopes(data)):
        raise OrderError("the file is split into dvips sections")
    starts = _page_starts(data)
    if len(starts) < 2:
        return data
    trailer = _TRAILER.search(data, starts[-1])
    if trailer is None:
        raise OrderError("no %%Trailer after the last page")
    bounds = starts + [trailer.start()]
    blocks = [data[bounds[i]:bounds[i + 1]] for i in range(len(starts))]
    out = []
    for ordinal, block in enumerate(reversed(blocks), 1):
        if not block.endswith(b"\n"):
            block += b"\n"
        out.append(_PAGE.sub(lambda m: b"%%Page: " + m.group(1) + b" " + str(ordinal).encode(),
                             block, count=1))
    head = data[:starts[0]]
    head = _PAGES.sub(lambda m: b"%%Pages: " + m.group(1), head, count=1)
    head = _PAGE_ORDER.sub(b"%%PageOrder: Ascend", head, count=1)
    return head + b"".join(out) + data[trailer.start():]
