"""Private helpers shared by the parsers."""

from __future__ import annotations


def split_lines(text: str) -> list[str]:
    """Split on '\\n' only (like `wc -l`), dropping one trailing empty piece and any '\\r'.

    ``str.splitlines`` also splits on form feeds and Unicode separators, which would
    make line numbers disagree with grep/editors, so it is not used.
    """
    if not text:
        return []
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [ln[:-1] if ln.endswith("\r") else ln for ln in lines]
