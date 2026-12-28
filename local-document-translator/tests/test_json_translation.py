from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

import download_model
import translate_json
from translator.cache import TranslationCache
from translator.json_job import JsonTranslationJob, assert_same_structure
from translator.text_plan import plan_text


class FakeTranslator:
    device = "cpu"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def translate_batch(self, texts):
        batch = list(texts)
        self.calls.append(batch)
        return [f"EN<{text}>" for text in batch]


class JsonTranslationTests(unittest.TestCase):
    def test_whitespace_only_segments_are_preserved_once(self):
        for source in (
            "甲\n   \n乙",
            " 甲\r\n\t \r\n乙\r\u3000\r丙 ",
            "甲 https://example.com/a   https://example.com/b 乙",
        ):
            with self.subTest(source=source):
                pieces = plan_text(source)
                self.assertEqual("".join(piece.text for piece in pieces), source)

    def test_dry_run_and_translation_use_the_immediate_key(self):
        source = {
            " Full-Name ": "张三",
            "姓名": "李四",
            "biography": "张三",
            "nested": [{"name": "张三"}, {"name": ["张三"]}],
        }
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / "input.json"
            path.write_text(json.dumps(source), encoding="utf-8")
            counts = translate_json.dry_run(path, 350)
            engine = FakeTranslator()
            with TranslationCache(directory / "cache.sqlite3", "fake", "zho_Hans", "eng_Latn") as cache:
                result, summary = JsonTranslationJob(engine, cache).translate_data(source)

        self.assertEqual(result[" Full-Name "], "Zhang San")
        self.assertEqual(result["姓名"], "Li Si")
        self.assertEqual(result["biography"], "EN<张三>")
        self.assertEqual(result["nested"], [{"name": "Zhang San"}, {"name": ["EN<张三>"]}])
        self.assertEqual(engine.calls, [["张三"]])
        self.assertEqual(summary.transliterated_name_values, 2)
        self.assertEqual(counts["unique_chinese_values"], 2)
        self.assertEqual(counts["translation_unit_characters"], 2)
        for field in ("string_values", "chinese_string_values", "unique_chinese_values", "translation_units"):
            self.assertEqual(counts[field], getattr(summary, field))

    def test_title_overrides_are_exact_and_language_specific(self):
        source = ["教授、博士生导师", " 博士生导师\n", "担任博士生导师"]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "cache.sqlite3"
            engine = FakeTranslator()
            with TranslationCache(path, "fake", "zho_Hans", "eng_Latn") as cache:
                cache.put(source[0], "Professors and Ph.D. students")
                result, summary = JsonTranslationJob(engine, cache).translate_data(source)
            self.assertEqual(
                result,
                ["Professor and doctoral supervisor", " Doctoral supervisor\n", "EN<担任博士生导师>"],
            )
            self.assertEqual(engine.calls, [["担任博士生导师"]])
            self.assertEqual(summary.cache_hits, 0)
            with TranslationCache(path, "fake", "zho_Hans", "fra_Latn") as cache:
                _, summary = JsonTranslationJob(FakeTranslator(), cache).translate_data(source)
            self.assertEqual(summary.translation_units, 3)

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


class ModelRepairTests(unittest.TestCase):
    def test_cli_repairs_incomplete_default_model_before_loading(self):
        files = {
            "config.json": b"{}",
            "sentencepiece.bpe.model": b"tokenizer",
            "shared_vocabulary.json": b'["token"]',
        }
        for filename, contents in (
            ("sentencepiece.bpe.model", None),
            ("sentencepiece.bpe.model", b""),
            ("config.json", None),
            ("config.json", b"{invalid"),
            ("shared_vocabulary.json", None),
            ("shared_vocabulary.json", b"not JSON"),
        ):
            with (
                self.subTest(filename=filename, contents=contents),
                tempfile.TemporaryDirectory() as temporary,
            ):
                directory = Path(temporary)
                model = directory / "model"
                model.mkdir()
                (model / "model.bin").write_bytes(b"weights")
                for name, data in files.items():
                    (model / name).write_bytes(data)
                if contents is None:
                    (model / filename).unlink()
                else:
                    (model / filename).write_bytes(contents)
                source = directory / "input.json"
                source.write_text('{"name": "张三"}', encoding="utf-8")

                def load_model(**kwargs):
                    self.assertTrue(download_model.validate_model(Path(kwargs["model_name"])))
                    return FakeTranslator()

                url = download_model.model_url(filename)
                response = httpx.Response(
                    200, content=files[filename], request=httpx.Request("GET", url)
                )
                argv = ["translate_json.py", str(source), "--cache", str(directory / "cache")]
                with (
                    patch.object(translate_json, "DEFAULT_MODEL", model),
                    patch.object(download_model, "MODEL_SIZE", len(b"weights")),
                    patch.object(httpx, "stream") as download,
                    patch.object(download_model, "_download_part") as download_part,
                    patch.object(translate_json, "NLLBTranslator", side_effect=load_model) as loader,
                    patch.object(translate_json, "configure_logging", return_value=(Mock(), None)),
                    patch("sys.argv", argv),
                    patch("builtins.print"),
                ):
                    download.return_value.__enter__.return_value = response
                    self.assertFalse(download_model.validate_model(model))
                    self.assertEqual(translate_json.main(), 0)
                    download.assert_called_once()
                    self.assertEqual(download.call_args.args, ("GET", url))
                    download_part.assert_not_called()
                    loader.assert_called_once()


if __name__ == "__main__":
    unittest.main()
