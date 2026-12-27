#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from translator.cache import TranslationCache
from translator.json_job import JsonTranslationJob, iter_string_values
from translator.nllb import NLLBTranslator
from translator.text_plan import contains_han, plan_text


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL = PROJECT_ROOT / "models" / "nllb-200-distilled-600M-ct2-int8"

# Keep Hugging Face runtime state inside the project and use its resumable HTTP
# downloader. The Xet backend can remain silent for long periods on large files.
os.environ.setdefault("HF_HOME", str(PROJECT_ROOT / "models" / "huggingface"))
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "600")


def default_output(input_path: Path) -> Path:
    return input_path.with_name(f"{input_path.stem}.en{input_path.suffix}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Translate Chinese string values in JSON to English while preserving its structure."
    )
    parser.add_argument("input", type=Path, help="Source JSON file")
    parser.add_argument("output", type=Path, nargs="?", help="Translated JSON file")
    parser.add_argument(
        "--model",
        default=str(DEFAULT_MODEL),
        help="Local CTranslate2 model path or Hugging Face repository name",
    )
    parser.add_argument("--source-lang", default="zho_Hans", help="NLLB source language code")
    parser.add_argument("--target-lang", default="eng_Latn", help="NLLB target language code")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--max-chars", type=int, default=350)
    parser.add_argument(
        "--model-cache",
        type=Path,
        default=PROJECT_ROOT / "models" / "huggingface",
        help="Project-local directory for downloaded model files",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=PROJECT_ROOT / "cache" / "translations.sqlite3",
    )
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect translation volume without loading or downloading the model",
    )
    return parser


def configure_logging() -> tuple[logging.Logger, Path]:
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = log_dir / f"translate_{stamp}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=(logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()),
    )
    return logging.getLogger("json-translator"), log_path


def dry_run(path: Path, max_chars: int) -> dict[str, int]:
    source = json.loads(path.read_text(encoding="utf-8-sig"))
    strings = list(iter_string_values(source))
    chinese = [value for value in strings if contains_han(value)]
    unique_values = list(dict.fromkeys(chinese))
    units = {
        piece.text
        for value in unique_values
        for piece in plan_text(value, max_chars)
        if piece.translatable
    }
    return {
        "string_values": len(strings),
        "chinese_string_values": len(chinese),
        "unique_chinese_values": len(unique_values),
        "translation_units": len(units),
        "translation_unit_characters": sum(map(len, units)),
    }


def main() -> int:
    args = build_parser().parse_args()
    input_path = args.input.resolve()
    output_path = (args.output or default_output(input_path)).resolve()
    logger, log_path = configure_logging()

    if not input_path.is_file():
        logger.error("Input file does not exist: %s", input_path)
        return 2

    if args.dry_run:
        print(json.dumps(dry_run(input_path, args.max_chars), indent=2))
        print(f"Log: {log_path}")
        return 0

    try:
        if Path(args.model).resolve() == DEFAULT_MODEL.resolve() and not (
            DEFAULT_MODEL / "model.bin"
        ).is_file():
            from download_model import ensure_default_model

            logger.info("The local NLLB model is missing; starting its resumable download")
            ensure_default_model(DEFAULT_MODEL)
        logger.info("Loading model %s", args.model)
        engine = NLLBTranslator(
            model_name=args.model,
            source_lang=args.source_lang,
            target_lang=args.target_lang,
            device=args.device,
            cache_dir=args.model_cache,
        )
        logger.info("Model loaded on %s", engine.device)
        with TranslationCache(args.cache, args.model, args.source_lang, args.target_lang) as cache:
            job = JsonTranslationJob(
                translator=engine,
                cache=cache,
                batch_size=args.batch_size,
                max_chars=args.max_chars,
                logger=logger,
            )
            summary = job.translate_file(input_path, output_path, overwrite=args.overwrite)
    except KeyboardInterrupt:
        logger.error("Interrupted. Completed translations remain in the cache for resume.")
        return 130
    except Exception:
        logger.exception("Translation failed; no incomplete output was published")
        return 1

    logger.info("Translation completed: %s", output_path)
    print(json.dumps(summary.__dict__, indent=2))
    print(f"Output: {output_path}")
    print(f"Log: {log_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
