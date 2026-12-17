import asyncio
import os
import threading
import time
from dataclasses import dataclass

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer


EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
EMBEDDING_DIMENSIONS = 384
EMBEDDING_BATCH_SIZE = max(1, int(os.getenv("EMBEDDING_BATCH_SIZE", "32")))
EMBEDDING_MAX_RETRIES = max(1, int(os.getenv("EMBEDDING_MAX_RETRIES", "3")))
EMBEDDING_RETRY_DELAY_SECONDS = float(os.getenv("EMBEDDING_RETRY_DELAY_SECONDS", "1"))
EMBEDDING_MAX_TOKENS = 512


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    model: str


class _OnnxTokenizer:
    def __init__(self, tokenizer: Tokenizer):
        self._tokenizer = tokenizer

    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return self._tokenizer.encode(text, add_special_tokens=add_special_tokens).ids

    def decode(self, ids: list[int], skip_special_tokens: bool = True) -> str:
        return self._tokenizer.decode(ids, skip_special_tokens=skip_special_tokens)


class _OnnxEmbeddingBackend:
    def __init__(self, model_name: str):
        model_path = hf_hub_download(
            repo_id=model_name,
            filename="onnx/model_O4.onnx",
        )
        tokenizer_path = hf_hub_download(
            repo_id=model_name,
            filename="tokenizer.json",
        )
        self.tokenizer = _OnnxTokenizer(Tokenizer.from_file(tokenizer_path))
        self._session = ort.InferenceSession(
            model_path,
            providers=["CPUExecutionProvider"],
        )
        self._input_names = [item.name for item in self._session.get_inputs()]

    def encode(self, texts: list[str], batch_size: int) -> np.ndarray:
        vectors = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            encodings = [
                self.tokenizer._tokenizer.encode(text, add_special_tokens=True)
                for text in batch
            ]
            lengths = [len(encoding.ids) for encoding in encodings]
            if max(lengths) > EMBEDDING_MAX_TOKENS:
                raise ValueError("Embedding input exceeds the model's 512-token limit")
            sequence_length = max(lengths)
            input_ids = np.zeros((len(batch), sequence_length), dtype=np.int64)
            attention_mask = np.zeros((len(batch), sequence_length), dtype=np.int64)
            token_type_ids = np.zeros((len(batch), sequence_length), dtype=np.int64)
            for row, encoding in enumerate(encodings):
                length = len(encoding.ids)
                input_ids[row, :length] = encoding.ids
                attention_mask[row, :length] = encoding.attention_mask
                token_type_ids[row, :length] = encoding.type_ids
            feeds = {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "token_type_ids": token_type_ids,
            }
            hidden = self._session.run(None, {name: feeds[name] for name in self._input_names})[0]
            mask = attention_mask[:, :, None].astype(np.float32)
            pooled = (hidden * mask).sum(axis=1) / np.clip(mask.sum(axis=1), 1e-9, None)
            pooled /= np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9, None)
            vectors.append(pooled)
        return np.concatenate(vectors, axis=0)


class LocalEmbeddingService:
    def __init__(self, model_name: str = EMBEDDING_MODEL):
        self.model_name = model_name
        self._model = None
        self._onnx_backend: _OnnxEmbeddingBackend | None = None
        self._backend = ""
        self._lock = threading.Lock()
        self._inference_lock = threading.Lock()

    def _load_model(self):
        if self._model is None and self._onnx_backend is None:
            with self._lock:
                if self._model is None and self._onnx_backend is None:
                    try:
                        from sentence_transformers import SentenceTransformer

                        model = SentenceTransformer(self.model_name, device="cpu")
                        model.max_seq_length = EMBEDDING_MAX_TOKENS
                        if model.get_sentence_embedding_dimension() != EMBEDDING_DIMENSIONS:
                            raise RuntimeError("The configured embedding model returned an unexpected dimension")
                        self._model = model
                        self._backend = "sentence-transformers"
                    except (ImportError, OSError):
                        self._onnx_backend = _OnnxEmbeddingBackend(self.model_name)
                        self._backend = "onnx"
        return self._model if self._model is not None else self._onnx_backend

    def warmup(self) -> None:
        self._load_model()

    @property
    def tokenizer(self):
        model = self._load_model()
        return model.tokenizer if self._backend == "sentence-transformers" else model.tokenizer

    @staticmethod
    def prepare_texts(texts: list[str], input_type: str) -> list[str]:
        if input_type not in {"document", "query"}:
            raise ValueError("Embedding input type must be document or query")
        prefix = "passage" if input_type == "document" else "query"
        prepared = [f"{prefix}: {text.strip()}" for text in texts]
        if any(not text.strip() for text in prepared):
            raise ValueError("Embedding input cannot be empty")
        return prepared

    def encode(self, texts: list[str], input_type: str) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult([], self.model_name)

        prefixed_texts = self.prepare_texts(texts, input_type)

        last_error: Exception | None = None
        for attempt in range(EMBEDDING_MAX_RETRIES):
            try:
                with self._inference_lock:
                    model = self._load_model()
                    if self._backend == "sentence-transformers":
                        vectors = model.encode(
                            prefixed_texts,
                            batch_size=EMBEDDING_BATCH_SIZE,
                            convert_to_numpy=True,
                            normalize_embeddings=True,
                            show_progress_bar=False,
                        )
                    else:
                        vectors = model.encode(prefixed_texts, EMBEDDING_BATCH_SIZE)
                result = vectors.tolist()
                if len(result) != len(texts):
                    raise RuntimeError("Embedding model returned an unexpected number of vectors")
                if any(len(vector) != EMBEDDING_DIMENSIONS for vector in result):
                    raise RuntimeError("Embedding model returned an unexpected vector dimension")
                return EmbeddingResult(result, self.model_name)
            except Exception as error:
                last_error = error
                if attempt + 1 < EMBEDDING_MAX_RETRIES:
                    time.sleep(EMBEDDING_RETRY_DELAY_SECONDS * (2**attempt))
        raise RuntimeError("Local embedding generation failed") from last_error

    async def encode_async(self, texts: list[str], input_type: str) -> EmbeddingResult:
        return await asyncio.to_thread(self.encode, texts, input_type)


embedding_service = LocalEmbeddingService()
