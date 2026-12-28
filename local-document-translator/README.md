# Local Document Translator

Translate Chinese string values in JSON files to English with an INT8 CTranslate2 build of Meta's NLLB-200 distilled 600M model. The tool preserves the JSON structure and writes a separate file, such as `results.en.json` for `results.json`. After you install the dependencies and download the model, translation runs offline.

Part of [China University Faculty Tools](../README.md).

## Contents

- [What it does](#what-it-does)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Output](#output)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## What it does

The tool reads one UTF-8 JSON document, with or without a byte order mark (BOM). It visits string values at every depth, including array elements and a string at the root. Use unique object keys. Python's JSON parser keeps only the last value for a duplicate key.

| Input | Behavior |
| --- | --- |
| Object keys, including Chinese keys | Preserves spelling and order. |
| Arrays and nested objects | Preserves nesting, array lengths, and element positions. |
| Numbers, booleans, and nulls | Preserves parsed values and types. |
| Strings without Han characters | Copies the entire value unchanged. |
| Strings containing Han characters | Translates eligible text, or converts recognized name values to Pinyin. |

The tool checks the parsed structure and non-string values twice, once in memory and again after reading back the temporary output. It publishes the validated file with an atomic rename. These checks cover structure, so review the wording of machine translations, especially titles and research terms.

### How translation works

1. `contains_han` matches characters in `U+3400–U+4DBF`, `U+4E00–U+9FFF`, and `U+F900–U+FAFF`. This is a character test. It can also match Japanese text, and it misses Han characters outside those ranges.
2. The tool identifies names by key and converts them to Pinyin as described below.
3. For other values, it copies recognized identifiers, including HTTP and HTTPS URLs, `www.` links, email addresses, and DOIs such as `10.1234/example`. URL and DOI matches can include adjacent punctuation or Chinese text. Separate them from prose with whitespace.
4. It processes each line separately, retaining line breaks and the leading and trailing whitespace of text segments. It copies whitespace-only segments exactly once. A segment containing Han characters can include English, numbers, and punctuation in the text sent to the model.
5. It splits long segments at `。`, `！`, `？`, `!`, `?`, `；`, or `;` where possible, then at the character limit if needed. The tool applies the glossary to matching chunks and treats each remaining chunk as a translation unit. It joins translated chunks with a space and reuses the same result for identical units.

### Names and Pinyin

For a string directly under a recognized key, `pypinyin` converts each run of Han characters to capitalized, space-separated syllables without tone marks. For example, `张三` becomes `Zhang San`. Surrounding text and punctuation stay in place. The tool trims and lowercases the key for matching and replaces spaces and hyphens with underscores.

The [`NAME_KEYS` set](translator/json_job.py#L76) contains `name`, `full_name`, `fullname`, `person_name`, `professor_name`, `faculty_name`, `teacher_name`, `author_name`, `chinese_name`, `姓名`, `教师姓名`, `教授姓名`, and `中文名`.

The tool checks the immediate key for each occurrence. If `张三` appears under both `name` and `biography`, the name becomes `Zhang San` and the biography goes through normal translation. String elements of an array also go through normal translation, even when the array is under a name key.

### Title glossary

For `zho_Hans` to `eng_Latn`, the [`CHINESE_TO_ENGLISH` glossary](translator/json_job.py#L93) maps `博士生导师` to “Doctoral supervisor” and `教授、博士生导师` to “Professor and doctoral supervisor.” The tool matches the entire chunk after separating surrounding whitespace. A longer sentence containing either title goes through normal translation. Glossary matches bypass the model and cache, including any earlier cached translation of the same title.

## Requirements

- **Python 3.10 or later.** [CI](../.github/workflows/ci.yml) tests Python 3.10 to 3.13. Pip selects compatible releases within the dependency ranges.
- **CPU.** A GPU is optional. CTranslate2 provides wheels for Linux (x86-64, AArch64), macOS (Intel, Apple silicon), and Windows (x86-64). Windows requires the Visual C++ runtime. For NVIDIA GPU execution, use a compatible CUDA 12.x installation on Linux or Windows. See [CTranslate2 installation](https://opennmt.net/CTranslate2/installation.html).
- **RAM.** The tool sets no fixed minimum. Allow several GB of free RAM for CPU translation. A sample run with CTranslate2 4.8.2 on macOS peaked at about 1.21 GiB. Larger files need more memory because the tool holds the document, translation plans, and rendered output in memory.
- **Disk.** Allow at least 1.2 GiB free for model setup, plus space for the virtual environment, input, output, cache, and logs. The four model files total **633,625,775 bytes** (about 604 MiB). Assembly temporarily needs **1,256,221,880 bytes** (about 1.17 GiB) because the downloaded parts and assembled weights coexist.
- **Network.** You need internet access to clone the repository, install packages, and download the model. The default local model works offline afterward. A dry run only needs the installed Python dependencies.

The dependencies are listed in [`requirements.txt`](requirements.txt).

| Package | Version range | Role |
| --- | --- | --- |
| `ctranslate2` | `>=4.8,<5` | Runs INT8 inference on CPU or CUDA. |
| `huggingface-hub` | `>=1.5,<2` | Downloads a repository snapshot when `--model` is a Hugging Face ID. |
| `httpx` | `>=0.28,<1` | Downloads the pinned default model over HTTPS. |
| `pypinyin` | `>=0.55,<1` | Converts recognized names to Pinyin. |
| `sentencepiece` | `>=0.2,<1` | Encodes source text and decodes translated tokens. |
| `tqdm` | `>=4.67,<5` | Displays download, assembly, and translation progress. |

## Installation

Clone the repository and enter the tool directory. Run the remaining commands from this directory.

```bash
git clone https://github.com/saqibalijavaid/china-university-faculty-tools.git
cd china-university-faculty-tools/local-document-translator
```

Create and activate the virtual environment on macOS or Linux.

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, use these commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the packages in the activated environment.

```bash
pip install -r requirements.txt
```

### Download the default model

Run the downloader while online. You can skip this step for [inspection](#inspect-without-the-model) and [testing](#testing).

```bash
python download_model.py
```

The script downloads four files to `models/nllb-200-distilled-600M-ct2-int8/`. These sizes are for the pinned revision listed in [Configuration](#configuration).

| File | Size in bytes | Purpose |
| --- | ---: | --- |
| `model.bin` | 622,596,105 | INT8 weights |
| `config.json` | 233 | Model configuration |
| `sentencepiece.bpe.model` | 4,852,054 | Tokenizer |
| `shared_vocabulary.json` | 6,177,383 | Token vocabulary |

The downloader checks each part's length and verifies the assembled `model.bin` against the pinned SHA-256 digest. On success, it removes the parts and prints `Model ready`, `Model bytes: 622596105`, and the expected digest. On a subsequent run it checks the weight file size, verifies that the other files are nonempty, and parses the configuration as a JSON object and the vocabulary as a JSON array. It prints the same digest without hashing the existing weights again.

Each translation using the default path runs these checks before loading the model. If a check fails, the tool automatically downloads the affected files and reuses valid files. For offline use, finish the download before disconnecting.

## Configuration

### Command-line arguments

```text
python translate_json.py input [output] [options]
```

The [CLI](translate_json.py#L31) resolves relative paths from the current working directory. The built-in model, cache, and log paths are relative to the tool directory. `download_model.py` takes no options.

| Argument | Default | Effect |
| --- | --- | --- |
| `input` | Required | Source JSON file. |
| `output` | Beside the input | Inserts `.en` before the last suffix. For example, `data.v1.json` becomes `data.v1.en.json`. A file without a suffix gains `.en`. |
| `-h`, `--help` | Off | Prints usage and exits. |
| `--model` | `models/nllb-200-distilled-600M-ct2-int8/` | Uses an existing local model directory or treats the argument as a Hugging Face repository ID. |
| `--source-lang` | `zho_Hans` | NLLB source language token for simplified Chinese. |
| `--target-lang` | `eng_Latn` | NLLB target language token for English. |
| `--device` | `auto` | Selects `cuda` when CTranslate2 reports a CUDA device, otherwise `cpu`. Set either explicitly to override detection. |
| `--batch-size` | `4` | Maximum uncached units per inference call. Use an integer of at least 1. |
| `--max-chars` | `350` | Maximum characters per chunk, before tokenization. Use an integer of at least 50. |
| `--model-cache` | `models/huggingface/` | Directory for Hugging Face snapshots. The translator creates it even when using a local model. |
| `--cache` | `cache/translations.sqlite3` | SQLite file for completed translations. |
| `--overwrite` | Off | Allows replacement of an existing output. Input and output must resolve to different paths. |
| `--dry-run` | Off | Counts strings and planned units without loading the model, opening the translation cache, or writing a translated file. |

Changing the language tokens leaves Han detection, Pinyin handling, and the `.en` suffix in effect. Choose an explicit output name for a different target language.

For a custom local model, supply a CTranslate2-compatible directory containing `sentencepiece.bpe.model`. If the directory does not exist, the tool calls `snapshot_download` with the supplied string as the repository ID. That route uses the repository's default revision and may contact Hugging Face even when cached. Use an existing local directory for offline operation.

### Environment variables

[`translate_json.py`](translate_json.py#L22) sets these defaults only when the variables are unset. They apply to Hugging Face Hub. The pinned downloader uses HTTPX directly.

| Variable | Default | Effect |
| --- | --- | --- |
| `HF_HOME` | `models/huggingface/` | Hugging Face runtime directory. `--model-cache` supplies the snapshot cache path explicitly. |
| `HF_HUB_DISABLE_XET` | `1` | Disables the Xet transfer backend. |
| `HF_HUB_DOWNLOAD_TIMEOUT` | `600` | Hub download timeout in seconds. |

### Model and download settings

The following settings are in the source. The CLI exposes no flags for them.

| File | Setting | Default and effect |
| --- | --- | --- |
| [`download_model.py`](download_model.py#L17) | `MODEL_REPO` | `luigi000/nllb-200-distilled-600M-ct2-int8` on Hugging Face. |
| `download_model.py` | `MODEL_REVISION` | `309f128a04cc38b0b36d67356c45cc814e2edd8d` pins all four files. |
| `download_model.py` | `MODEL_SIZE` | `622_596_105` bytes for `model.bin`. |
| `download_model.py` | `MODEL_SHA256` | `398726640cc2a02cc6a35277fa3cf2159ce8a1a66b48aa1b6c8837a47e3dd00c` for the assembled weights. |
| `download_model.py` | `REQUIRED_SMALL_FILES` | `config.json`, `sentencepiece.bpe.model`, and `shared_vocabulary.json`. |
| `download_model.py` | `PART_SIZE`, `DEFAULT_WORKERS` | 8 MiB per part, with up to 8 concurrent downloads. The final part is shorter. |
| `download_model.py` | `attempts`, `timeout` | 8 attempts per small file and 12 per part. HTTPX uses 180 seconds for network operations and 30 seconds for connection setup. Failed attempts wait 2, 4, 6 seconds, and so on, up to 20 seconds. |
| [`translator/nllb.py`](translator/nllb.py#L10) | `compute_type` | `int8` on both devices. |
| `translator/nllb.py` | `num_beams` | `4` candidates in beam search. The tool uses the first hypothesis. |
| `translator/nllb.py` | `max_decoding_length` | `512` output tokens per unit. |
| `translator/nllb.py` | `max_input_length` | CTranslate2 default of `1024` input tokens, including the language token and `</s>`. Longer inputs are truncated. |
| `translator/nllb.py` | `device_index`, `inter_threads`, `intra_threads` | CTranslate2 defaults to device `0`, one parallel translator, and automatic CPU thread selection (`0`, normally 4 threads). |

See the [CTranslate2 Translator API](https://opennmt.net/CTranslate2/python/ctranslate2.Translator.html) and [threading guide](https://opennmt.net/CTranslate2/parallel.html) for library defaults.

## Usage

### Inspect without the model

```bash
python translate_json.py examples/sample_zh.json --dry-run
```

The [sample](examples/sample_zh.json) produces these counts, followed by a `Log:` line.

```json
{
  "string_values": 6,
  "chinese_string_values": 4,
  "unique_chinese_values": 4,
  "translation_units": 2,
  "translation_unit_characters": 12
}
```

The first two counts include repeated occurrences. `unique_chinese_values` counts distinct full strings containing Han characters, including names and glossary matches. The last two fields count distinct planned units and their combined character length. Both modes use the same plan, which excludes Pinyin conversions and glossary matches from the unit counts.

### Translate a file

For a file called `input.json` in the current directory, the default output is `input.en.json`.

```bash
python translate_json.py input.json
```

To select a destination, force CPU execution, and use smaller batches, run the following command. The tool creates missing output directories.

```bash
python translate_json.py input.json output/english.json --device cpu --batch-size 2 --max-chars 200
```

Add `--overwrite` to replace an existing destination. To resume an interrupted job, rerun the same command with the same cache, model argument, and language pair.

### Translate the sample

The default destination, [`examples/sample_zh.en.json`](examples/sample_zh.en.json), is already tracked. Use `output/` to keep the example intact.

```bash
python translate_json.py examples/sample_zh.json output/sample_zh.en.json --device cpu
```

With an empty cache, the summary is followed by `Output:` and `Log:` lines containing the resolved paths.

```json
{
  "string_values": 6,
  "chinese_string_values": 4,
  "unique_chinese_values": 4,
  "translation_units": 2,
  "cache_hits": 0,
  "translated_units": 2,
  "transliterated_name_values": 1,
  "residual_chinese_units": 0
}
```

The name becomes `Zhang San`. The two research topics go to NLLB. The email, profile URL, boolean, number, and null retain their values. A repeat run with `--overwrite` and the same cache reports two hits and zero newly translated units.

The tool generated the tracked sample with the local model and an empty cache. The glossary supplies “Professor and doctoral supervisor” because NLLB alone renders `教授、博士生导师` as “Professors and Ph.D. students.” Check important terms against the source before using the output.

### Translate scraper output

Run the command for the JSON file your scraper produced. These examples write to the translator's ignored `output/` directory.

```bash
python translate_json.py ../zju-professor-scraper/results.json output/zju.en.json
python translate_json.py ../hzau-professor-scraper/results/all_professors.json output/hzau.en.json
python translate_json.py ../nwafu-professor-scraper/professors.json output/nwafu.en.json
```

You can also try the [redacted ZJU sample](../zju-professor-scraper/sample_results.json) without scraping. The NWAFU scraper collects English profiles, so inspect its file with `--dry-run` first to see whether any values contain Han characters.

```bash
python translate_json.py ../zju-professor-scraper/sample_results.json output/zju-sample.en.json
```

## Output

### Files and logs

| Location | Contents |
| --- | --- |
| `input.en.json` or the specified destination | UTF-8 JSON without a BOM. The tool infers indentation, ASCII escaping, and whether to end with a newline. It rewrites the JSON, so spacing and numeric notation can change. |
| `.input.en.json.tmp` beside the destination | Temporary file named `.<output filename>.tmp`. The tool reads it back before replacing the destination. A failed write or validation can leave it behind. |
| `cache/translations.sqlite3` | Persistent SQLite translation cache in write-ahead logging (WAL) mode. |
| `logs/translate_YYYYMMDDTHHMMSSZ.log` | UTF-8 log with a UTC filename timestamp. The tool sends INFO and higher messages to the file and standard error, including model loading, counts, completion, and errors. Runs starting in the same second append to the same file. A successful dry run creates an empty log. |
| `models/nllb-200-distilled-600M-ct2-int8/` | Default model files. Incomplete downloads can leave `.parts/`, `.partial` files, or `model.assembling`. |
| `models/huggingface/` | Default Hub snapshot cache. |

The [`.gitignore`](.gitignore) excludes `.venv/`, `models/`, `cache/`, `logs/`, and `output/`. A default `.en.json` file outside those directories may appear in Git. Keep scraped contact details and cached text private.

### Translation cache and counts

The `translations` table stores `cache_key`, `model`, `source_lang`, `target_lang`, `source_text`, `translated_text`, and `created_at`. The key is the SHA-256 digest of the model argument, language codes, and exact source unit joined with NUL characters. The cache stores readable text and commits each successful unit immediately. Pinyin conversions and glossary matches bypass the cache.

`cache_hits` and `translated_units` count distinct units retrieved and newly translated, respectively. Together they equal `translation_units`. `transliterated_name_values` counts distinct name strings. `residual_chinese_units` counts translated units that still contain Han characters, including cache hits. A nonzero count calls for review and does not stop publication.

### Exit codes

| Code | Meaning for `translate_json.py` |
| --- | --- |
| `0` | Translation, dry run, or help succeeded. |
| `1` | Translation failed, for example because of invalid JSON, a model error, or an existing output. An uncaught dry-run error also normally exits with 1. |
| `2` | Invalid CLI arguments or missing input file. |
| `130` | Keyboard interrupt during model setup or translation. |

`download_model.py` returns 0 on success. Download and validation failures propagate as exceptions.

## Project structure

```text
local-document-translator/
├── .gitignore
├── README.md
├── download_model.py
├── requirements.txt
├── translate_json.py
├── examples/
│   ├── sample_zh.json
│   └── sample_zh.en.json
├── tests/
│   └── test_json_translation.py
└── translator/
    ├── __init__.py
    ├── cache.py
    ├── json_job.py
    ├── nllb.py
    └── text_plan.py
```

- [`download_model.py`](download_model.py) downloads, assembles, and validates the pinned model.
- [`translate_json.py`](translate_json.py) handles arguments, logging, dry runs, and job execution.
- [`translator/__init__.py`](translator/__init__.py) exports `JsonTranslationJob` and `TranslationSummary`.
- [`translator/cache.py`](translator/cache.py) reads and writes the SQLite cache.
- [`translator/json_job.py`](translator/json_job.py) traverses JSON, handles names, batches units, checks structure, and publishes the output.
- [`translator/nllb.py`](translator/nllb.py) loads the model and tokenizer and runs inference.
- [`translator/text_plan.py`](translator/text_plan.py) detects Han characters, protects identifiers, and splits text into units.

## Testing

Run the [unit tests](tests/test_json_translation.py) from the tool directory with the virtual environment active.

```bash
python -m unittest discover -s tests -v
```

The nine tests run offline without a model. They use a fake translator and temporary files to check structure, whitespace, URLs, Pinyin, dry-run counts, glossary matches, deduplication, cache reuse, and separate output files. The model repair test uses mocked HTTP responses. To exercise actual inference, run the [sample translation](#translate-the-sample).

See the [contributing guide](../CONTRIBUTING.md) before opening a pull request.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Missing model or tokenizer | Run `python download_model.py` while online. For a custom model, check the directory passed to `--model` and its `sentencepiece.bpe.model` file. |
| Interrupted download | Rerun `python download_model.py`. The downloader reuses complete parts of the expected size and retries missing or short parts. A proxy must support HTTP range requests and return status `206`. |
| SHA-256 mismatch | Stop the downloader, remove the default model directory's `.parts/` folder, and download again. A damaged part can have the expected length. |
| Invalid model JSON or corrupted weights | Run `python download_model.py` while online to repair malformed JSON. If the weights are corrupted but have the expected size, move `model.bin` out of the default model directory first to force a fresh download. |
| Out of memory or CUDA error | Try `--device cpu --batch-size 1 --max-chars 150`. For very large documents, split the input into smaller valid JSON files. |
| Output already exists | Choose a new destination or use `--overwrite`. The sample already has a tracked translation. |
| Structure mismatch | Read the failing JSON path in the log. Check the input and any remaining temporary file, then retry with a separate destination. The validator blocks publication on a mismatch. |
| Cache error, stale results, or database lock | Stop other writers and check directory permissions. Try `--cache cache/fresh.sqlite3` to isolate the problem. Replacing model files at the same path leaves the old cache keys valid. |
| Unexpected wording or untranslated characters | Check the source and target language codes, the recognized name keys, and identifier boundaries. Inspect `residual_chinese_units` and compare the output with the original. |

## License

[MIT](../LICENSE) © Saqib Ali Javaid

The model has a separate license. Meta's [NLLB-200 distilled 600M](https://huggingface.co/facebook/nllb-200-distilled-600M) and the [`luigi000/nllb-200-distilled-600M-ct2-int8` conversion](https://huggingface.co/luigi000/nllb-200-distilled-600M-ct2-int8) used by this tool are licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The model requires attribution and is limited to noncommercial use.
