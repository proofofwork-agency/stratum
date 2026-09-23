"""Compile explicitly specified fenced replacements without a model call.

This is deliberately narrow: ambiguous or partial instructions fall through to
the ordinary coding agent, and the parent verifier still decides the outcome.
"""
from __future__ import annotations

import re


_PAIR = re.compile(
    r"^[ \t]*Replace this(?:[^\n:]*)?:[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*```[^\r\n]*\r?\n(?P<old>.*?)\r?\n```[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*[ \t]*with:[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*"
    r"```[^\r\n]*\r?\n(?P<new>.*?)\r?\n```",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
_CLAIM = re.compile(r"^[ \t]*Replace this\b", re.IGNORECASE | re.MULTILINE)
_COMPLETE = re.compile(r"\b(?:make exactly (?:this|these) changes?|do not modify anything else)\b", re.IGNORECASE)


def compile_exact_replacements(objective: str, source: str) -> tuple[str, int] | None:
    """Return an exact candidate and count, or None if any part is ambiguous."""
    if not isinstance(objective, str) or not isinstance(source, str) or len(objective) > 64_000:
        return None
    if not _COMPLETE.search(objective):
        return None
    pairs = list(_PAIR.finditer(objective))
    if not pairs or len(pairs) > 20 or len(_CLAIM.findall(objective)) != len(pairs):
        return None
    spans = []
    for pair in pairs:
        old, new = pair.group("old"), pair.group("new")
        if not old or old == new or len(old) > 12_000 or len(new) > 12_000:
            return None
        if source.count(old) != 1:
            return None
        start = source.index(old)
        spans.append((start, start + len(old), new))
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        return None
    chunks, cursor = [], 0
    for start, end, new in spans:
        chunks.extend((source[cursor:start], new))
        cursor = end
    chunks.append(source[cursor:])
    candidate = "".join(chunks)
    return (candidate, len(spans)) if candidate != source else None
