"""Two small local models: one for embeddings, one for reranking. No API key or usage cost."""

from collections.abc import Sequence
from typing import Protocol

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
DIMENSIONS = 384
# The model's authors recommend this for questions. Passages are embedded without it.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    name: str

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]: ...

    def embed_query(self, query: str) -> np.ndarray: ...

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]: ...


class LocalEmbedder:
    name = MODEL

    def __init__(self):
        self._model = None
        self._reranker = None

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        if not texts:
            return []
        if self._model is None:  # loaded only when needed: an unchanged sync never needs it
            from fastembed import TextEmbedding

            self._model = TextEmbedding(MODEL)
        return list(self._model.embed(list(texts), batch_size=16))

    def embed_query(self, query: str) -> np.ndarray:
        return self.embed([QUERY_INSTRUCTION + query])[0]

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]:
        """Score each text by reading it together with the query. Slower, and more precise."""
        if self._reranker is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._reranker = TextCrossEncoder(RERANK_MODEL)
        return list(self._reranker.rerank(query, list(texts), batch_size=16))
