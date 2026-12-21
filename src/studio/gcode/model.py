"""Lossless G-code document model.

Every line keeps its exact original text and line terminator. A document that has not been edited
re-serialises to the identical byte sequence (non-UTF-8 bytes are preserved via surrogateescape).
Edits are text-level and the edited line is re-parsed, so parsing remains the single source of truth.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Optional

from ..errors import GCodeError
from .registry import STRING_ARG_COMMANDS, is_known

_SPLIT = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
_CMD = re.compile(r"\s*(?:[Nn]\s*(\d+)\s*)?(?:([GMTgmt])\s*(\d+)(?:\.(\d+))?)?")
_PARAM = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))?")
_CHECKSUM = re.compile(r"\*\s*\d+\s*$")


@dataclass(frozen=True)
class Param:
    letter: str          # upper-cased
    text: Optional[str]  # exact numeric text, None for flag words (e.g. "X" in "G28 X")
    start: int           # span in the line's raw text
    end: int

    @property
    def value(self) -> Optional[float]:
        return float(self.text) if self.text is not None else None


@dataclass(frozen=True)
class GCodeLine:
    index: int
    raw: str                      # without terminator
    eol: str                      # "\n", "\r\n", "\r" or "" (last line)
    line_number: Optional[int]    # N-word
    command: Optional[str]        # normalised, e.g. "G1", "M104", "G29.1"; None for blank/comment
    params: tuple[Param, ...] = ()
    comment: Optional[str] = None  # text after ';' (without it)
    args_text: Optional[str] = None  # free text args for M117 etc.
    warnings: tuple[str, ...] = ()

    def get(self, letter: str) -> Optional[float]:
        for p in self.params:
            if p.letter == letter:
                return p.value
        return None

    def has(self, letter: str) -> bool:
        return any(p.letter == letter for p in self.params)

    def serialize(self) -> str:
        return self.raw + self.eol


def parse_line(raw: str, eol: str = "\n", index: int = 0) -> GCodeLine:
    semi = raw.find(";")
    code = raw if semi < 0 else raw[:semi]
    comment = None if semi < 0 else raw[semi + 1:]
    warnings: list[str] = []
    m = _CMD.match(code)
    assert m is not None  # pattern can match empty
    n_word, letter, num, frac = m.groups()
    command = None
    if letter:
        command = f"{letter.upper()}{int(num)}" + (f".{frac}" if frac else "")
    pos = m.end()
    cs = _CHECKSUM.search(code, pos)
    end = cs.start() if cs else len(code)
    params: list[Param] = []
    args_text = None
    if command in STRING_ARG_COMMANDS:
        args_text = code[pos:end].strip() or None
    else:
        while pos < end:
            if code[pos].isspace():
                pos += 1
                continue
            pm = _PARAM.match(code, pos)
            if not pm or pm.end() > end:
                warnings.append(f"unparseable text at column {pos}: {code[pos:end].strip()!r}")
                break
            params.append(Param(pm.group(1).upper(), pm.group(2), pm.start(), pm.end()))
            pos = pm.end()
    if command is None and params and not comment and not warnings:
        warnings.append("words without a G/M/T command")
    return GCodeLine(index, raw, eol, int(n_word) if n_word else None, command, tuple(params),
                     comment, args_text, tuple(warnings))


@dataclass
class GCodeDocument:
    lines: list[GCodeLine] = field(default_factory=list)
    original_sha256: str = ""
    original_size: int = 0

    # -- construction / serialisation ------------------------------------------------------
    @classmethod
    def from_bytes(cls, data: bytes) -> "GCodeDocument":
        text = data.decode("utf-8", errors="surrogateescape")
        lines: list[GCodeLine] = []
        for i, chunk in enumerate(_SPLIT.findall(text)):
            body = chunk.rstrip("\r\n")
            lines.append(parse_line(body, chunk[len(body):], i))
        return cls(lines, hashlib.sha256(data).hexdigest(), len(data))

    @classmethod
    def from_text(cls, text: str) -> "GCodeDocument":
        return cls.from_bytes(text.encode("utf-8"))

    @classmethod
    def from_path(cls, path: str | Path) -> "GCodeDocument":
        return cls.from_bytes(Path(path).read_bytes())

    def to_bytes(self) -> bytes:
        return "".join(l.serialize() for l in self.lines).encode("utf-8", errors="surrogateescape")

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.to_bytes())

    @property
    def is_unmodified(self) -> bool:
        """True iff serialisation is byte-identical to the imported bytes (hash comparison)."""
        data = self.to_bytes()
        return len(data) == self.original_size and hashlib.sha256(data).hexdigest() == self.original_sha256

    def __iter__(self) -> Iterator[GCodeLine]:
        return iter(self.lines)

    def __len__(self) -> int:
        return len(self.lines)

    # -- explicit edits (the only way content changes) -------------------------------------
    def replace_line_text(self, index: int, new_raw: str) -> GCodeLine:
        old = self.lines[index]
        if "\n" in new_raw or "\r" in new_raw:
            raise GCodeError("replacement text must be a single line")
        self.lines[index] = parse_line(new_raw, old.eol, index)
        return self.lines[index]

    def set_param(self, index: int, letter: str, value_text: str) -> GCodeLine:
        """Replace (or append) one word, leaving the rest of the line byte-identical."""
        line, letter = self.lines[index], letter.upper()
        for p in line.params:
            if p.letter == letter:
                raw = line.raw[:p.start] + f"{letter}{value_text}" + line.raw[p.end:]
                return self.replace_line_text(index, raw)
        semi = line.raw.find(";")
        head = line.raw if semi < 0 else line.raw[:semi].rstrip()
        tail = "" if semi < 0 else " " + line.raw[semi:]
        return self.replace_line_text(index, f"{head} {letter}{value_text}{tail}")

    # -- reports ---------------------------------------------------------------------------
    def command_counts(self) -> Counter:
        return Counter(l.command for l in self.lines if l.command)

    def unknown_commands(self) -> Counter:
        """Commands not in the registry. They are preserved verbatim; this is informational."""
        return Counter({c: n for c, n in self.command_counts().items() if not is_known(c)})
