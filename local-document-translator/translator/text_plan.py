from __future__ import annotations

import re
from dataclasses import dataclass


HAN_RE = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]")

# These spans carry identifiers, not natural language. They are copied exactly.
PROTECTED_RE = re.compile(
    r"("  # Keep the match as a split result.
    r"https?://[^\s<>\"']+"
    r"|www\.[^\s<>\"']+"
    r"|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
    r"|(?:doi\s*:\s*)?10\.\d{4,9}/[^\s<>\"']+"
    r")",
    flags=re.IGNORECASE,
)

FULL_IDENTIFIER_RE = re.compile(
    r"^(?:"
    r"https?://\S+"
    r"|www\.\S+"
    r"|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
    r"|(?:doi\s*:\s*)?10\.\d{4,9}/\S+"
    r"|[0-9a-f]{8}-[0-9a-f-]{27,}"
    r"|[0-9a-f]{24,}"
    r")$",
    flags=re.IGNORECASE,
)

SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[。！？!?；;])")


@dataclass(frozen=True)
class TextPiece:
    text: str
    translatable: bool


def contains_han(text: str) -> bool:
    return bool(HAN_RE.search(text))


def should_translate(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped and contains_han(stripped) and not FULL_IDENTIFIER_RE.fullmatch(stripped))


def _hard_split(text: str, max_chars: int) -> list[str]:
    return [text[index : index + max_chars] for index in range(0, len(text), max_chars)]


def _chunks(text: str, max_chars: int) -> list[str]:
    """Split long prose at sentence boundaries, with a safe hard fallback."""
    if len(text) <= max_chars:
        return [text]

    sentences = [part for part in SENTENCE_BOUNDARY_RE.split(text) if part]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_hard_split(sentence, max_chars))
            continue
        if current and len(current) + len(sentence) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current += sentence
    if current:
        chunks.append(current)
    return chunks


def _plan_unprotected(text: str, max_chars: int) -> list[TextPiece]:
    pieces: list[TextPiece] = []
    # Preserve every original newline exactly. Each line is independently translated.
    for line in re.split(r"(\r\n|\r|\n)", text):
        if not line:
            continue
        if line in {"\r\n", "\r", "\n"}:
            pieces.append(TextPiece(line, False))
            continue
        leading = line[: len(line) - len(line.lstrip())]
        trailing = line[len(line.rstrip()) :]
        core_end = len(line) - len(trailing) if trailing else len(line)
        core = line[len(leading) : core_end]
        if leading:
            pieces.append(TextPiece(leading, False))
        if should_translate(core):
            chunks = _chunks(core, max_chars)
            for index, chunk in enumerate(chunks):
                if index:
                    pieces.append(TextPiece(" ", False))
                pieces.append(TextPiece(chunk, True))
        elif core:
            pieces.append(TextPiece(core, False))
        if trailing:
            pieces.append(TextPiece(trailing, False))
    return pieces


def plan_text(text: str, max_chars: int = 350) -> list[TextPiece]:
    if max_chars < 50:
        raise ValueError("max_chars must be at least 50")
    if not should_translate(text):
        return [TextPiece(text, False)]

    pieces: list[TextPiece] = []
    for part in PROTECTED_RE.split(text):
        if not part:
            continue
        if PROTECTED_RE.fullmatch(part):
            pieces.append(TextPiece(part, False))
        else:
            pieces.extend(_plan_unprotected(part, max_chars))
    return pieces

