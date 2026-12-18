"""Embedding back-ends. Both return L2-normalised vectors."""

import hashlib
import math
from collections import Counter
from typing import Protocol

import numpy as np

from ..config import Settings
from ..textnorm import stem, tokens


class Embedder(Protocol):
    name: str
    dimensions: int

    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder:
    """Character n-gram hashing. No download, deterministic, good enough for CI and the zero-setup demo.

    It matches spelling, not meaning. Use `fastembed` (a multilingual sentence-transformer) for real
    semantic search; the eval prints which one produced the numbers.
    """

    name = "hashing-ngram"
    dimensions = 2048

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._embed(t) for t in texts])

    def _embed(self, text: str) -> np.ndarray:
        features: Counter[str] = Counter()
        for token in tokens(text):
            features[f"w:{stem(token)}"] += 2
            padded = f"<{token}>"
            for n in (3, 4):
                for i in range(len(padded) - n + 1):
                    features[padded[i:i + n]] += 1
        vector = np.zeros(self.dimensions, dtype=np.float32)
        for feature, count in features.items():
            h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "big")
            vector[h % self.dimensions] += (1 if h >> 63 else -1) * (1 + math.log(count))
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm else vector


class FastEmbedder:
    def __init__(self, model: str):
        from fastembed import TextEmbedding

        self.name = model
        self._model = TextEmbedding(model)
        self.dimensions = len(next(iter(self._model.embed(["boyut"]))))

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = np.stack(list(self._model.embed(texts))).astype(np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def build_embedder(settings: Settings) -> Embedder:
    return FastEmbedder(settings.embedding_model) if settings.embedding_provider == "fastembed" else HashingEmbedder()
