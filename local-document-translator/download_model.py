#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx
from tqdm import tqdm


PROJECT_ROOT = Path(__file__).resolve().parent
MODEL_REPO = "luigi000/nllb-200-distilled-600M-ct2-int8"
MODEL_REVISION = "309f128a04cc38b0b36d67356c45cc814e2edd8d"
MODEL_SIZE = 622_596_105
MODEL_SHA256 = "398726640cc2a02cc6a35277fa3cf2159ce8a1a66b48aa1b6c8837a47e3dd00c"
PART_SIZE = 8 * 1024 * 1024
DEFAULT_WORKERS = 8
REQUIRED_SMALL_FILES = (
    "config.json",
    "sentencepiece.bpe.model",
    "shared_vocabulary.json",
)


def model_url(filename: str) -> str:
    return (
        f"https://huggingface.co/{MODEL_REPO}/resolve/"
        f"{MODEL_REVISION}/{filename}"
    )


def _valid_small_file(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    if path.suffix != ".json":
        return True
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(data, dict if path.name == "config.json" else list)


def _download_small(filename: str, destination: Path, attempts: int = 8) -> None:
    temporary = destination.with_suffix(destination.suffix + ".partial")
    for attempt in range(1, attempts + 1):
        try:
            with httpx.stream(
                "GET",
                model_url(filename),
                follow_redirects=True,
                timeout=httpx.Timeout(180, connect=30),
            ) as response:
                response.raise_for_status()
                with temporary.open("wb") as output:
                    for block in response.iter_bytes(1024 * 1024):
                        output.write(block)
            if temporary.stat().st_size == 0:
                raise RuntimeError(f"Downloaded an empty {filename}")
            os.replace(temporary, destination)
            return
        except Exception:
            if attempt == attempts:
                raise
            time.sleep(min(attempt * 2, 20))


def _part_bounds(part_index: int) -> tuple[int, int]:
    start = part_index * PART_SIZE
    return start, min(start + PART_SIZE - 1, MODEL_SIZE - 1)


def _download_part(part_index: int, parts_dir: Path, attempts: int = 12) -> Path:
    start, end = _part_bounds(part_index)
    expected_size = end - start + 1
    destination = parts_dir / f"{part_index:05d}.part"
    if destination.is_file() and destination.stat().st_size == expected_size:
        return destination
    temporary = destination.with_suffix(".partial")

    for attempt in range(1, attempts + 1):
        try:
            with httpx.stream(
                "GET",
                model_url("model.bin"),
                headers={"Range": f"bytes={start}-{end}"},
                follow_redirects=True,
                timeout=httpx.Timeout(180, connect=30),
            ) as response:
                if response.status_code != 206:
                    raise RuntimeError(
                        f"Range {start}-{end} returned HTTP {response.status_code}, expected 206"
                    )
                with temporary.open("wb") as output:
                    for block in response.iter_bytes(1024 * 1024):
                        output.write(block)
            actual_size = temporary.stat().st_size
            if actual_size != expected_size:
                raise RuntimeError(
                    f"Part {part_index} has {actual_size} bytes, expected {expected_size}"
                )
            os.replace(temporary, destination)
            return destination
        except Exception:
            temporary.unlink(missing_ok=True)
            if attempt == attempts:
                raise
            time.sleep(min(attempt * 2, 20))
    raise AssertionError("unreachable")


def _assemble(parts_dir: Path, destination: Path, part_count: int) -> None:
    temporary = destination.with_suffix(".assembling")
    digest = hashlib.sha256()
    with temporary.open("wb") as output:
        for part_index in tqdm(range(part_count), desc="Assembling model", unit="part"):
            part = parts_dir / f"{part_index:05d}.part"
            with part.open("rb") as source:
                while block := source.read(1024 * 1024):
                    output.write(block)
                    digest.update(block)

    actual_size = temporary.stat().st_size
    if actual_size != MODEL_SIZE:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(f"Assembled model has {actual_size} bytes, expected {MODEL_SIZE}")
    actual_digest = digest.hexdigest()
    if actual_digest != MODEL_SHA256:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(
            f"Model SHA-256 mismatch: {actual_digest}; expected {MODEL_SHA256}"
        )
    os.replace(temporary, destination)


def validate_model(model_dir: Path) -> bool:
    model_file = model_dir / "model.bin"
    if not model_file.is_file() or model_file.stat().st_size != MODEL_SIZE:
        return False
    return all(_valid_small_file(model_dir / filename) for filename in REQUIRED_SMALL_FILES)


def ensure_default_model(
    model_dir: Path = PROJECT_ROOT / "models" / "nllb-200-distilled-600M-ct2-int8",
    workers: int = DEFAULT_WORKERS,
) -> Path:
    model_dir.mkdir(parents=True, exist_ok=True)
    if validate_model(model_dir):
        return model_dir

    for filename in REQUIRED_SMALL_FILES:
        if not _valid_small_file(model_dir / filename):
            _download_small(filename, model_dir / filename)

    model_file = model_dir / "model.bin"
    if not model_file.is_file() or model_file.stat().st_size != MODEL_SIZE:
        parts_dir = model_dir / ".parts"
        parts_dir.mkdir(parents=True, exist_ok=True)
        part_count = (MODEL_SIZE + PART_SIZE - 1) // PART_SIZE
        missing = [
            index
            for index in range(part_count)
            if not (parts_dir / f"{index:05d}.part").is_file()
            or (parts_dir / f"{index:05d}.part").stat().st_size
            != _part_bounds(index)[1] - _part_bounds(index)[0] + 1
        ]
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(_download_part, index, parts_dir): index for index in missing
            }
            progress = tqdm(total=len(missing), desc="Downloading model", unit="part")
            try:
                for future in as_completed(futures):
                    future.result()
                    progress.update(1)
            finally:
                progress.close()
        _assemble(parts_dir, model_file, part_count)
        shutil.rmtree(parts_dir)

    if not validate_model(model_dir):
        raise RuntimeError("Downloaded model failed validation")
    return model_dir


def main() -> int:
    model_dir = ensure_default_model()
    print(f"Model ready: {model_dir}")
    print(f"Model bytes: {(model_dir / 'model.bin').stat().st_size}")
    print(f"SHA-256: {MODEL_SHA256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

