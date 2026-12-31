"""Four ways to search the same chunks."""

from dataclasses import dataclass, replace

import psycopg

from docsearch.embed import Embedder

MODES = ("vector", "keyword", "hybrid", "rerank")
CANDIDATES = 30


@dataclass(frozen=True)
class Hit:
    doc_id: str
    chunk_index: int
    heading: str
    content: str
    score: float


def search(
    conn: psycopg.Connection, embedder: Embedder, query: str, mode: str = "vector", limit: int = 5
) -> list[Hit]:
    if mode == "vector":
        return _vector(conn, embedder, query, limit)
    if mode == "keyword":
        return _keyword(conn, query, limit)
    if mode == "hybrid":
        return _fuse(
            _vector(conn, embedder, query, CANDIDATES), _keyword(conn, query, CANDIDATES), limit
        )
    if mode == "rerank":
        return _rerank(embedder, query, _vector(conn, embedder, query, CANDIDATES), limit)
    raise ValueError(f"mode must be one of {MODES}")


def _vector(conn, embedder: Embedder, query: str, limit: int) -> list[Hit]:
    vector = embedder.embed_query(query)
    rows = conn.execute(
        "select doc_id, chunk_index, heading, content, 1 - (embedding <=> %(v)s) "
        "from chunks order by embedding <=> %(v)s limit %(n)s",
        {"v": vector, "n": limit},
    )
    return [Hit(*r) for r in rows]


def _keyword(conn, query: str, limit: int) -> list[Hit]:
    # Match any word, not all of them: a whole question rarely appears in one passage.
    rows = conn.execute(
        "with q as (select replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery as t) "
        "select doc_id, chunk_index, heading, content, ts_rank_cd(search_text, t, 1) as score "
        "from chunks, q where search_text @@ t order by score desc, doc_id, chunk_index limit %s",
        (query, limit),
    )
    return [Hit(*r) for r in rows]


def _fuse(first: list[Hit], second: list[Hit], limit: int) -> list[Hit]:
    """Reciprocal rank fusion: combine by position, as the two scores are not comparable."""
    hits, scores = {}, {}
    for ranking in (first, second):
        for position, hit in enumerate(ranking, start=1):
            key = (hit.doc_id, hit.chunk_index)
            hits[key] = hit
            scores[key] = scores.get(key, 0.0) + 1 / (60 + position)
    best = sorted(scores, key=scores.get, reverse=True)[:limit]
    return [replace(hits[k], score=scores[k]) for k in best]


def _rerank(embedder: Embedder, query: str, hits: list[Hit], limit: int) -> list[Hit]:
    """Let a slower, more precise model reorder the best vector results."""
    if not hits:
        return []
    scores = embedder.rerank(query, [f"{h.heading}\n{h.content}" for h in hits])
    rescored = [replace(h, score=float(s)) for h, s in zip(hits, scores, strict=True)]
    return sorted(rescored, key=lambda h: h.score, reverse=True)[:limit]
