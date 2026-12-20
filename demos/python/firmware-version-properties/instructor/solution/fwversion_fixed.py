"""Firmware version strings, reference fix. See SPEC.md and instructor/NOTES.md."""

from __future__ import annotations

import re
from dataclasses import dataclass

_IDENT = re.compile(r"^[0-9A-Za-z-]+$")
_NUMBER = re.compile(r"^(0|[1-9][0-9]*)$")
_DIGITS = re.compile(r"^[0-9]+$")


class VersionError(ValueError):
    pass


@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: tuple[str, ...] = ()

    def __str__(self) -> str:
        text = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            text += "-" + ".".join(self.prerelease)
        if self.build:
            text += "+" + ".".join(self.build)
        return text

    def __lt__(self, other: Version) -> bool:
        return compare(self, other) < 0

    def __le__(self, other: Version) -> bool:
        return compare(self, other) <= 0

    def __gt__(self, other: Version) -> bool:
        return compare(self, other) > 0

    def __ge__(self, other: Version) -> bool:
        return compare(self, other) >= 0


def _number(part: str) -> int:
    if not _NUMBER.match(part):
        raise VersionError(f"not a number without leading zeros: {part!r}")
    return int(part)


def _identifiers(text: str, numeric_leading_zero_ok: bool) -> tuple[str, ...]:
    idents = tuple(text.split("."))
    for ident in idents:
        if not _IDENT.match(ident):
            raise VersionError(f"bad identifier {ident!r}")
        if _DIGITS.match(ident) and not numeric_leading_zero_ok and not _NUMBER.match(ident):
            raise VersionError(f"leading zero in {ident!r}")
    return idents


def parse(text: str) -> Version:
    if not isinstance(text, str):
        raise VersionError("version must be a string")

    build: tuple[str, ...] = ()
    if "+" in text:
        text, build_text = text.split("+", 1)
        build = _identifiers(build_text, numeric_leading_zero_ok=True)

    prerelease: tuple[str, ...] = ()
    if "-" in text:
        text, pre_text = text.split("-", 1)
        prerelease = _identifiers(pre_text, numeric_leading_zero_ok=False)

    parts = text.split(".")
    if len(parts) != 3:
        raise VersionError(f"expected MAJOR.MINOR.PATCH, got {text!r}")
    major, minor, patch = (_number(p) for p in parts)
    return Version(major, minor, patch, prerelease, build)


def _compare_identifiers(a: str, b: str) -> int:
    a_num, b_num = bool(_DIGITS.match(a)), bool(_DIGITS.match(b))
    if a_num and b_num:
        x, y = int(a), int(b)
        return (x > y) - (x < y)
    if a_num:
        return -1
    if b_num:
        return 1
    return (a > b) - (a < b)


def compare(a: Version, b: Version) -> int:
    core_a = (a.major, a.minor, a.patch)
    core_b = (b.major, b.minor, b.patch)
    if core_a != core_b:
        return 1 if core_a > core_b else -1

    if a.prerelease and not b.prerelease:
        return -1
    if b.prerelease and not a.prerelease:
        return 1

    for x, y in zip(a.prerelease, b.prerelease):
        result = _compare_identifiers(x, y)
        if result:
            return result
    return (len(a.prerelease) > len(b.prerelease)) - (len(a.prerelease) < len(b.prerelease))


def bump(version: Version, part: str) -> Version:
    if part == "major":
        return Version(version.major + 1, 0, 0)
    if part == "minor":
        return Version(version.major, version.minor + 1, 0)
    if part == "patch":
        return Version(version.major, version.minor, version.patch + 1)
    raise VersionError(f"unknown part {part!r}")


def latest(versions: list[Version], include_prerelease: bool = False) -> Version | None:
    candidates = [v for v in versions if include_prerelease or not v.prerelease]
    if not candidates:
        return None
    best = candidates[0]
    for v in candidates[1:]:
        if compare(v, best) > 0:
            best = v
    return best
