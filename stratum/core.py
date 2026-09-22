"""Shared serialization, identifiers and explicitly named budget accounting."""

from __future__ import annotations

import hashlib
import json
import re


class StratumError(ValueError):
    """A rejected input or an unmet evidence requirement."""


class BudgetError(StratumError):
    """Required context cannot fit without dropping mandatory state."""


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


STOP = set("a an the to is are of in on for and or this that with how what where when why does do from as by be which it".split())


def words(text: str) -> list[str]:
    split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [w for w in re.findall(r"[\w]+", split.lower()) if w not in STOP and len(w) > 1]


class Meter:
    """Count exact local tokenizer units, or clearly labeled UTF-8 bytes.

    Neither mode claims to count provider chat framing, cached billing or reasoning.
    The compiler accounts for the complete JSON request it owns.
    """

    def __init__(self, encoding: str = "utf8_bytes"):
        self.name = encoding
        self.encoder = None
        if encoding != "utf8_bytes":
            try:
                import tiktoken
                self.encoder = tiktoken.get_encoding(encoding)
            except ImportError as exc:
                raise StratumError("Install stratum-context-runtime[tokens] for tokenizer budgets") from exc

    def count(self, text: str) -> int:
        if self.encoder:
            return len(self.encoder.encode(text, disallowed_special=()))
        return len(text.encode("utf-8"))

    def value(self, obj) -> int:
        return self.count(dump(obj))
