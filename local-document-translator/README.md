# Local JSON Translator

Translate Chinese string values in any JSON file to English with an INT8-quantized
build of Meta's NLLB-200 distilled 600M model while preserving the JSON's keys,
nesting, arrays, value types, and order.
The source file is never modified.

## Environment

All dependencies are installed inside this project's virtual environment:

```bash
.venv/bin/python -m pip install -r requirements.txt
```

## Inspect without downloading the model

```bash
.venv/bin/python translate_json.py input.json --dry-run
```

## Translate

```bash
.venv/bin/python translate_json.py input.json
```

On the first run, the pinned INT8 model is downloaded in resumable, checksummed
parts. It can also be prepared explicitly:

```bash
.venv/bin/python download_model.py
```

The default output is `input.en.json`. An explicit destination is also accepted:

```bash
.venv/bin/python translate_json.py input.json translated/output.json
```

Useful options:

```text
--device auto|cpu|cuda
--batch-size 4
--overwrite
--cache cache/translations.sqlite3
```

The model is downloaded on first use into this project's `models/huggingface`
directory; it does not use a global model directory. Successful translation units are stored in the project's SQLite
translation cache, so an interrupted job can be restarted without repeating
completed work.

The NLLB model is licensed under CC-BY-NC-4.0 and is intended for
non-commercial use. The INT8 build is approximately 600 MB and is optimized for
CPU inference with CTranslate2.

## Guarantees

- Object keys are never translated or renamed.
- Arrays, nesting, numbers, booleans, nulls, and key order are preserved.
- Only string values containing Chinese characters are translated.
- Chinese values under common personal-name keys are romanized to Pinyin instead
  of being semantically translated.
- URLs, email addresses, and DOI identifiers embedded in values are protected.
- Repeated text is translated only once.
- The output is written atomically only after a structural validation pass.
- A failure does not publish a partially translated output file.
