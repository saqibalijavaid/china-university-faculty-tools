from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path


class NLLBTranslator:
    """CPU-efficient NLLB translator backed by CTranslate2 INT8."""

    def __init__(
        self,
        model_name: str,
        source_lang: str,
        target_lang: str,
        device: str = "auto",
        cache_dir: Path | str | None = None,
        max_decoding_length: int = 512,
        num_beams: int = 4,
    ) -> None:
        try:
            import ctranslate2
            import sentencepiece
            from huggingface_hub import snapshot_download
        except ImportError as exc:  # pragma: no cover - exercised by installation smoke test
            raise RuntimeError(
                "NLLB dependencies are missing. Install them with "
                "'.venv/bin/python -m pip install -r requirements.txt'."
            ) from exc

        self.ctranslate2 = ctranslate2
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.max_decoding_length = max_decoding_length
        self.num_beams = num_beams
        self.cache_dir = Path(cache_dir).resolve() if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.device = self._resolve_device(device)
        local_model = Path(model_name).expanduser()
        if local_model.is_dir():
            self.model_path = local_model.resolve()
        else:
            self.model_path = Path(
                snapshot_download(
                    repo_id=model_name,
                    cache_dir=self.cache_dir,
                )
            )
        sentencepiece_path = self.model_path / "sentencepiece.bpe.model"
        if not sentencepiece_path.is_file():
            raise FileNotFoundError(f"NLLB tokenizer is missing: {sentencepiece_path}")
        self.sentencepiece = sentencepiece.SentencePieceProcessor(
            model_file=str(sentencepiece_path)
        )
        self.model = ctranslate2.Translator(
            str(self.model_path),
            device=self.device,
            compute_type="int8",
        )

    def _resolve_device(self, requested: str) -> str:
        if requested != "auto":
            return requested
        if self.ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
        return "cpu"

    def translate_batch(self, texts: Sequence[str]) -> list[str]:
        if not texts:
            return []
        source_tokens = [
            [self.source_lang]
            + self.sentencepiece.encode(text, out_type=str)
            + ["</s>"]
            for text in texts
        ]
        results = self.model.translate_batch(
            source_tokens,
            target_prefix=[[self.target_lang] for _ in source_tokens],
            beam_size=self.num_beams,
            max_decoding_length=self.max_decoding_length,
        )
        translated: list[str] = []
        for result in results:
            tokens = [
                token
                for token in result.hypotheses[0]
                if token not in {self.target_lang, "</s>"}
            ]
            translated.append(self.sentencepiece.decode(tokens))
        return translated
