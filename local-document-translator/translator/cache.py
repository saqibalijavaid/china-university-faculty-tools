from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path


class TranslationCache:
    """Persistent translation memory keyed by model, language pair, and text."""

    def __init__(self, path: Path, model: str, source_lang: str, target_lang: str) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.connection = sqlite3.connect(path)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS translations (
                cache_key TEXT PRIMARY KEY,
                model TEXT NOT NULL,
                source_lang TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                source_text TEXT NOT NULL,
                translated_text TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self.connection.commit()

    def _key(self, text: str) -> str:
        material = "\0".join((self.model, self.source_lang, self.target_lang, text))
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def get(self, text: str) -> str | None:
        row = self.connection.execute(
            "SELECT translated_text FROM translations WHERE cache_key = ?",
            (self._key(text),),
        ).fetchone()
        return row[0] if row else None

    def put(self, source_text: str, translated_text: str) -> None:
        self.connection.execute(
            """
            INSERT OR REPLACE INTO translations (
                cache_key, model, source_lang, target_lang,
                source_text, translated_text
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                self._key(source_text),
                self.model,
                self.source_lang,
                self.target_lang,
                source_text,
                translated_text,
            ),
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> TranslationCache:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

