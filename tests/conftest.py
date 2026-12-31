import hashlib
import os

import numpy as np
import pytest

from docsearch import db
from docsearch.embed import DIMENSIONS


class FakeEmbedder:
    """Deterministic vectors without a model, and a record of what was embedded."""

    name = "fake"

    def __init__(self):
        self.embedded: list[str] = []

    def embed(self, texts):
        self.embedded += texts
        return [self._vector(t) for t in texts]

    def embed_query(self, query):
        return self._vector(query)

    def rerank(self, query, texts):
        return [float(query in t) for t in texts]

    @staticmethod
    def _vector(text):
        seed = int.from_bytes(hashlib.sha256(text.encode()).digest()[:4], "big")
        return np.random.default_rng(seed).normal(size=DIMENSIONS).astype(np.float32)


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def conn():
    """Tables in a temporary schema, so tests never touch a real index."""
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("set DATABASE_URL to run the database tests")
    with db.connect() as connection:
        connection.execute("drop schema if exists docsearch_test cascade")
        connection.execute("create schema docsearch_test")
        connection.execute("set search_path = docsearch_test, public")
        connection.execute(db.SCHEMA)
        yield connection
        connection.execute("drop schema docsearch_test cascade")
