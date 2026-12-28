from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from pypinyin import lazy_pinyin
from tqdm import tqdm

from .cache import TranslationCache
from .text_plan import TextPiece, contains_han, plan_text


class BatchTranslator(Protocol):
    def translate_batch(self, texts: Sequence[str]) -> list[str]: ...


@dataclass(frozen=True)
class JsonStyle:
    indent: int | str | None
    ensure_ascii: bool
    final_newline: bool


@dataclass(frozen=True)
class TranslationSummary:
    string_values: int
    chinese_string_values: int
    unique_chinese_values: int
    translation_units: int
    cache_hits: int
    translated_units: int
    transliterated_name_values: int
    residual_chinese_units: int


@dataclass(frozen=True)
class DocumentPlan:
    string_values: int
    chinese_string_values: int
    unique_chinese_values: int
    names: set[str]
    pieces: dict[str, list[TextPiece]]
    units: list[str]


def detect_json_style(raw: str) -> JsonStyle:
    final_newline = raw.endswith("\n")
    indent_match = re.search(r"\n([ \t]+)[\"}]", raw)
    if not indent_match:
        indent: int | str | None = None
    else:
        whitespace = indent_match.group(1)
        indent = "\t" if "\t" in whitespace else len(whitespace)
    # If the source uses literal non-ASCII text, keep the output readable too.
    ensure_ascii = not any(ord(character) > 127 for character in raw)
    return JsonStyle(indent=indent, ensure_ascii=ensure_ascii, final_newline=final_newline)


def _iter_string_fields(value: Any, key: str | None = None):
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, Mapping):
        for child_key, child in value.items():
            yield from _iter_string_fields(child, child_key)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_string_fields(child)


NAME_KEYS = {
    "name",
    "full_name",
    "fullname",
    "person_name",
    "professor_name",
    "faculty_name",
    "teacher_name",
    "author_name",
    "chinese_name",
    "姓名",
    "教师姓名",
    "教授姓名",
    "中文名",
}


CHINESE_TO_ENGLISH = {
    "博士生导师": "Doctoral supervisor",
    "教授、博士生导师": "Professor and doctoral supervisor",
}


def _is_name_key(key: str | None) -> bool:
    if key is None:
        return False
    normalized = key.strip().lower().replace("-", "_").replace(" ", "_")
    return normalized in NAME_KEYS


def plan_document(
    source: Any, max_chars: int, source_lang: str, target_lang: str
) -> DocumentPlan:
    glossary = CHINESE_TO_ENGLISH if (source_lang, target_lang) == ("zho_Hans", "eng_Latn") else {}
    string_count = 0
    chinese_count = 0
    names: set[str] = set()
    pieces: dict[str, list[TextPiece]] = {}
    for key, text in _iter_string_fields(source):
        string_count += 1
        if not contains_han(text):
            continue
        chinese_count += 1
        if _is_name_key(key):
            names.add(text)
        elif text not in pieces:
            pieces[text] = [
                TextPiece(glossary[piece.text], False)
                if piece.translatable and piece.text in glossary
                else piece
                for piece in plan_text(text, max_chars)
            ]

    units = list(
        dict.fromkeys(
            piece.text
            for text_pieces in pieces.values()
            for piece in text_pieces
            if piece.translatable
        )
    )
    return DocumentPlan(
        string_values=string_count,
        chinese_string_values=chinese_count,
        unique_chinese_values=len(names.union(pieces)),
        names=names,
        pieces=pieces,
        units=units,
    )


def name_to_pinyin(text: str) -> str:
    """Romanize Han sequences while preserving surrounding punctuation/text."""
    def replace(match: re.Match[str]) -> str:
        return " ".join(syllable.capitalize() for syllable in lazy_pinyin(match.group(0)))

    return re.sub(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]+", replace, text)


def assert_same_structure(source: Any, translated: Any, path: str = "$") -> None:
    if type(source) is not type(translated):
        raise ValueError(
            f"Structure mismatch at {path}: {type(source).__name__} != "
            f"{type(translated).__name__}"
        )
    if isinstance(source, dict):
        if list(source) != list(translated):
            raise ValueError(f"Object keys or key order changed at {path}")
        for key in source:
            assert_same_structure(source[key], translated[key], f"{path}.{key}")
    elif isinstance(source, list):
        if len(source) != len(translated):
            raise ValueError(f"Array length changed at {path}")
        for index, (source_item, translated_item) in enumerate(zip(source, translated)):
            assert_same_structure(source_item, translated_item, f"{path}[{index}]")
    elif not isinstance(source, str) and source != translated:
        raise ValueError(f"Non-string value changed at {path}")


def replace_string_values(
    value: Any, translations: Mapping[str, str], names: Mapping[str, str], key: str | None = None
) -> Any:
    if isinstance(value, str):
        replacements = names if _is_name_key(key) else translations
        return replacements.get(value, value)
    if isinstance(value, dict):
        return {
            child_key: replace_string_values(child, translations, names, child_key)
            for child_key, child in value.items()
        }
    if isinstance(value, list):
        return [replace_string_values(child, translations, names) for child in value]
    return value


class JsonTranslationJob:
    def __init__(
        self,
        translator: BatchTranslator,
        cache: TranslationCache,
        batch_size: int = 4,
        max_chars: int = 350,
        logger: logging.Logger | None = None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.translator = translator
        self.cache = cache
        self.batch_size = batch_size
        self.max_chars = max_chars
        self.logger = logger or logging.getLogger(__name__)

    def translate_data(self, source: Any) -> tuple[Any, TranslationSummary]:
        plan = plan_document(source, self.max_chars, self.cache.source_lang, self.cache.target_lang)
        units = plan.units

        translated_units: dict[str, str] = {}
        missing: list[str] = []
        for unit in units:
            cached = self.cache.get(unit)
            if cached is None:
                missing.append(unit)
            else:
                translated_units[unit] = cached

        cache_hits = len(units) - len(missing)
        self.logger.info(
            "Found %d string values, %d Chinese-bearing values, %d unique units, %d cached",
            plan.string_values,
            plan.chinese_string_values,
            len(units),
            cache_hits,
        )

        progress = tqdm(total=len(missing), unit="text", desc="Translating", disable=not missing)
        try:
            for index in range(0, len(missing), self.batch_size):
                batch = missing[index : index + self.batch_size]
                outputs = self.translator.translate_batch(batch)
                if len(outputs) != len(batch):
                    raise RuntimeError(
                        f"Translator returned {len(outputs)} result(s) for {len(batch)} input(s)"
                    )
                for original, output in zip(batch, outputs):
                    cleaned = output.strip()
                    if not cleaned:
                        raise RuntimeError("Translator returned an empty result")
                    translated_units[original] = cleaned
                    self.cache.put(original, cleaned)
                    progress.update(1)
        finally:
            progress.close()

        names = {original: name_to_pinyin(original) for original in plan.names}
        translations: dict[str, str] = {}
        for original, pieces in plan.pieces.items():
            translations[original] = "".join(
                translated_units[piece.text] if piece.translatable else piece.text
                for piece in pieces
            )

        result = replace_string_values(source, translations, names)
        assert_same_structure(source, result)
        residual_count = sum(
            1
            for unit in units
            if contains_han(translated_units.get(unit, ""))
        )
        summary = TranslationSummary(
            string_values=plan.string_values,
            chinese_string_values=plan.chinese_string_values,
            unique_chinese_values=plan.unique_chinese_values,
            translation_units=len(units),
            cache_hits=cache_hits,
            translated_units=len(missing),
            transliterated_name_values=len(names),
            residual_chinese_units=residual_count,
        )
        return result, summary

    def translate_file(self, input_path: Path, output_path: Path, overwrite: bool = False) -> TranslationSummary:
        input_path = input_path.resolve()
        output_path = output_path.resolve()
        if input_path == output_path:
            raise ValueError("Input and output paths must be different")
        if output_path.exists() and not overwrite:
            raise FileExistsError(f"Output already exists: {output_path}. Use --overwrite to replace it.")

        raw = input_path.read_text(encoding="utf-8-sig")
        style = detect_json_style(raw)
        source = json.loads(raw)
        result, summary = self.translate_data(source)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_name(f".{output_path.name}.tmp")
        rendered = json.dumps(
            result,
            ensure_ascii=style.ensure_ascii,
            indent=style.indent,
            separators=(",", ":") if style.indent is None else None,
        )
        if style.final_newline:
            rendered += "\n"
        temporary_path.write_text(rendered, encoding="utf-8")

        # Re-read the exact artifact before publishing it.
        saved = json.loads(temporary_path.read_text(encoding="utf-8"))
        assert_same_structure(source, saved)
        os.replace(temporary_path, output_path)
        return summary
