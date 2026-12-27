from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from translator.cache import TranslationCache
from translator.json_job import JsonTranslationJob, assert_same_structure
from translator.text_plan import plan_text


class FakeTranslator:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def translate_batch(self, texts):
        batch = list(texts)
        self.calls.append(batch)
        return [f"EN<{text}>" for text in batch]


class JsonTranslationTests(unittest.TestCase):
    def test_structure_keys_and_non_strings_are_preserved(self):
        source = {
            "中文键不能改变": "动物遗传育种",
            "nested": [1, True, None, {"email": "person@example.com", "text": "研究方向"}],
        }
        with tempfile.TemporaryDirectory() as temporary:
            cache_path = Path(temporary) / "cache.sqlite3"
            engine = FakeTranslator()
            with TranslationCache(cache_path, "fake", "zho_Hans", "eng_Latn") as cache:
                result, summary = JsonTranslationJob(engine, cache, batch_size=2).translate_data(source)

        assert_same_structure(source, result)
        self.assertEqual(list(result), list(source))
        self.assertEqual(result["nested"][:3], [1, True, None])
        self.assertEqual(result["nested"][3]["email"], "person@example.com")
        self.assertEqual(summary.chinese_string_values, 2)

    def test_name_fields_use_pinyin_instead_of_semantic_translation(self):
        source = {"name": "张三", "biography": "张三研究动物遗传学"}
        with tempfile.TemporaryDirectory() as temporary:
            cache_path = Path(temporary) / "cache.sqlite3"
            engine = FakeTranslator()
            with TranslationCache(cache_path, "fake", "zho_Hans", "eng_Latn") as cache:
                result, summary = JsonTranslationJob(engine, cache).translate_data(source)

        self.assertEqual(result["name"], "Zhang San")
        self.assertEqual(result["biography"], "EN<张三研究动物遗传学>")
        self.assertEqual(summary.transliterated_name_values, 1)

    def test_repeated_values_use_one_translation_unit_and_cache(self):
        source = ["动物科学", "动物科学", {"value": "动物科学"}]
        with tempfile.TemporaryDirectory() as temporary:
            cache_path = Path(temporary) / "cache.sqlite3"
            first_engine = FakeTranslator()
            with TranslationCache(cache_path, "fake", "zho_Hans", "eng_Latn") as cache:
                result, first = JsonTranslationJob(first_engine, cache).translate_data(source)
            second_engine = FakeTranslator()
            with TranslationCache(cache_path, "fake", "zho_Hans", "eng_Latn") as cache:
                _, second = JsonTranslationJob(second_engine, cache).translate_data(source)

        self.assertEqual(result[0], result[1])
        self.assertEqual(first.translation_units, 1)
        self.assertEqual(first.translated_units, 1)
        self.assertEqual(second.cache_hits, 1)
        self.assertEqual(second_engine.calls, [])

    def test_urls_and_newlines_are_preserved(self):
        source = "个人主页：https://example.com/a?id=1\n研究方向"
        pieces = plan_text(source)
        protected = "".join(piece.text for piece in pieces if not piece.translatable)
        self.assertIn("https://example.com/a?id=1", protected)
        self.assertIn("\n", protected)

    def test_file_output_is_separate_and_structurally_identical(self):
        source = {"name": "张三", "items": ["研究方向", 7]}
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            input_path = directory / "input.json"
            output_path = directory / "input.en.json"
            input_path.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n")
            with TranslationCache(directory / "cache.sqlite3", "fake", "zh", "en") as cache:
                JsonTranslationJob(FakeTranslator(), cache).translate_file(input_path, output_path)
            saved = json.loads(output_path.read_text())

        assert_same_structure(source, saved)
        self.assertEqual(input_path.name, "input.json")
        self.assertTrue(output_path.name.endswith(".en.json"))


if __name__ == "__main__":
    unittest.main()
