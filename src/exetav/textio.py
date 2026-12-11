"""Decoding of the two text inputs (handoff and manifest) from bytes (SIF-DEV-010).

Windows tools commonly write a UTF-8 byte-order mark (Windows PowerShell 5.1 ``-Encoding UTF8``, Notepad) or UTF-16
(Windows PowerShell 5.1 ``>`` and ``Out-File``). Silently misreading such a file is worse than refusing it, so:

* a leading UTF-8 byte-order mark is removed (it is an encoding signature, not text);
* UTF-16 or UTF-32 text (a byte-order mark, or NUL bytes: NUL is representable in UTF-8, but the input policy rejects it) is not read at all;
* nothing else is guessed: any other file is decoded as strict UTF-8.

Pure functions; no file access, no subprocess, no network.
"""

from __future__ import annotations

import re

UTF8_BOM = b"\xef\xbb\xbf"
# UTF-32 first: the UTF-32 LE mark starts with the UTF-16 LE mark.
_WIDE_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff", b"\xff\xfe", b"\xfe\xff")
_LINE_END = re.compile(rb"\r\n|\r|\n")


def looks_like_wide_text(raw: bytes) -> bool:
    """True for UTF-16 or UTF-32 text (or binary data): a UTF-16/UTF-32 mark, or any NUL byte."""
    return raw.startswith(_WIDE_BOMS) or b"\x00" in raw


def not_utf8_text_message(what: str) -> str:
    return (f"{what} is not UTF-8 text: it looks like UTF-16 or UTF-32 (or binary data). Save it as UTF-8; "
            "nothing was checked.")


def has_repeated_utf8_bom(raw: bytes) -> bool:
    """True when two or more UTF-8 byte-order marks lead the data (SIF-DEV-010A). Exactly one is accepted."""
    return raw.startswith(UTF8_BOM * 2)


def repeated_bom_message(what: str) -> str:
    return (f"{what} starts with more than one UTF-8 byte-order mark; exactly one optional mark is accepted. "
            "Re-save it as UTF-8 with a single mark or none; nothing was checked.")


def strip_utf8_bom(raw: bytes) -> bytes:
    """Remove one leading UTF-8 byte-order mark. Callers reject a repeated mark first (has_repeated_utf8_bom)."""
    return raw[len(UTF8_BOM):] if raw.startswith(UTF8_BOM) else raw


def decode_lossy(raw: bytes) -> tuple[str, int | None]:
    """Decode UTF-8 text. Returns (text, first_bad_line); the line is None when every byte was valid.

    Undecodable bytes become U+FFFD, so the caller must say so. Line numbers follow Markdown line endings (LF, CR or
    CRLF), counted in the bytes before the first undecodable one, and so match the lines of the decoded text.
    """
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return raw.decode("utf-8", errors="replace"), len(_LINE_END.findall(raw[:exc.start])) + 1
