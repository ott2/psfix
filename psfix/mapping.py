"""Mapping files: what the user says about a document's fonts (TOML).

    [fonts]
    Fv = "cmr17 @ 20.74pt"     # exact name and size
    Fu = "cmsy10 @ 1.2X"       # name and magnification
    Ft = "cmsy*"               # family: psfix picks the font and size
    Fq = "cmsl10 | cmr10"      # choose between these only
    Fa = "keep"                # leave as a bitmap
    "doc1/Fa" = "cmr8"         # a font inside an included figure

    [candidates]
    include = ["wncyr*"]       # TFM name patterns to consider as well
    exclude = ["icm*"]         # never consider these
    magnifications = [1.0, 1.095]   # treat these as the likeliest

Several files can be given; later ones override earlier ones.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class MappingError(ValueError):
    """A mapping file or font spec could not be read."""


@dataclass(frozen=True)
class Alternative:
    pattern: str                  # TFM name, or a glob (cmsy*)
    size_pt: float | None = None
    mag: float | None = None

    def __str__(self) -> str:
        if self.size_pt is not None:
            return f"{self.pattern} @ {self.size_pt:g}pt"
        if self.mag is not None:
            return f"{self.pattern} @ {self.mag:g}X"
        return self.pattern

    @property
    def is_exact(self) -> bool:
        return not any(ch in self.pattern for ch in "*?[") and (
            self.size_pt is not None or self.mag is not None)


@dataclass(frozen=True)
class FontSpec:
    keep: bool = False
    alternatives: tuple[Alternative, ...] = ()

    def __str__(self) -> str:
        return "keep" if self.keep else " | ".join(map(str, self.alternatives))


_NAME = r"[A-Za-z0-9_\-*?\[\]]+"
_ALT = re.compile(rf"^\s*({_NAME})\s*(?:@\s*(?:([\d.]+)\s*(pt|X|x)|\*))?\s*$")


def parse_spec(text: str) -> FontSpec:
    """Parse "keep", "cmr10", "cmr10 @ 1.2X", "cmr17 @ 20.74pt", "cmsy*",
    or alternatives separated by "|"."""
    if text.strip().lower() == "keep":
        return FontSpec(keep=True)
    alts = []
    for part in text.split("|"):
        m = _ALT.match(part)
        if not m:
            raise MappingError(f"cannot read font spec {text!r} (at {part.strip()!r})")
        pattern, number, unit = m.groups()
        size = mag = None
        if number is not None:
            try:
                value = float(number)
            except ValueError:
                raise MappingError(f"bad number in font spec {text!r}") from None
            if value <= 0:
                raise MappingError(f"size must be positive in {text!r}")
            if unit == "pt":
                size = value
            else:
                mag = value
        alts.append(Alternative(pattern, size, mag))
    return FontSpec(alternatives=tuple(alts))


@dataclass
class Mapping:
    fonts: dict[str, FontSpec] = field(default_factory=dict)
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    magnifications: tuple[float, ...] = ()
    sources: list[Path] = field(default_factory=list)

    def update(self, other: Mapping) -> None:
        """Merge ``other`` in; it wins where both say something."""
        self.fonts.update(other.fonts)
        self.include = tuple(dict.fromkeys(self.include + other.include))
        self.exclude = tuple(dict.fromkeys(self.exclude + other.exclude))
        if other.magnifications:
            self.magnifications = other.magnifications
        self.sources += other.sources


def _strings(value, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise MappingError(f"{where} must be a list of strings")
    return tuple(value)


def parse_mapping(text: str, source: Path | None = None) -> Mapping:
    where = str(source) if source else "mapping"
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise MappingError(f"{where}: {e}") from None
    unknown = set(data) - {"fonts", "candidates"}
    if unknown:
        raise MappingError(f"{where}: unknown section(s) {', '.join(sorted(unknown))}")
    m = Mapping(sources=[source] if source else [])
    fonts = data.get("fonts", {})
    if not isinstance(fonts, dict):
        raise MappingError(f"{where}: [fonts] must be a table")
    for key, value in fonts.items():
        if not isinstance(value, str):
            raise MappingError(f"{where}: fonts.{key} must be a string")
        try:
            m.fonts[key] = parse_spec(value)
        except MappingError as e:
            raise MappingError(f"{where}: fonts.{key}: {e}") from None
    cands = data.get("candidates", {})
    if not isinstance(cands, dict):
        raise MappingError(f"{where}: [candidates] must be a table")
    unknown = set(cands) - {"include", "exclude", "magnifications"}
    if unknown:
        raise MappingError(f"{where}: unknown key(s) in [candidates]: {', '.join(sorted(unknown))}")
    if "include" in cands:
        m.include = _strings(cands["include"], f"{where}: candidates.include")
    if "exclude" in cands:
        m.exclude = _strings(cands["exclude"], f"{where}: candidates.exclude")
    if "magnifications" in cands:
        mags = cands["magnifications"]
        if not isinstance(mags, list) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in mags):
            raise MappingError(f"{where}: candidates.magnifications must be a list of positive numbers")
        m.magnifications = tuple(float(v) for v in mags)
    return m


def read_mapping(path: str | Path) -> Mapping:
    path = Path(path)
    return parse_mapping(path.read_text(encoding="utf-8"), path)


def document_map_path(ps: Path) -> Path:
    """foo.ps or foo.ps.gz -> foo.psfix.toml, beside it."""
    name = ps.name
    for suffix in (".ps.gz", ".ps", ".eps", ".gz"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return ps.with_name(name + ".psfix.toml")


def load(ps: Path, extra: list[Path]) -> Mapping:
    """The --map files in order, then the document's own file if present."""
    m = Mapping()
    for p in extra:
        m.update(read_mapping(p))
    own = document_map_path(ps)
    if own.exists() and own.resolve() not in {p.resolve() for p in extra}:
        m.update(read_mapping(own))
    return m


def toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else '"' + key.replace('"', '\\"') + '"'
