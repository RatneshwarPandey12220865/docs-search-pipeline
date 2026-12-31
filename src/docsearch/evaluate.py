"""Measure how often the right passage is found."""

import json
import time
from pathlib import Path

import psycopg

from docsearch.embed import Embedder
from docsearch.search import Hit, search

DEPTH = 10


def load_questions(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def is_answer(hit: Hit, question: dict) -> bool:
    """The right document is not enough: the passage must contain the answer text."""
    return hit.doc_id == question["doc"] and _plain(question["answer"]) in _plain(hit.content)


def check_questions(conn: psycopg.Connection, questions: list[dict]) -> list[str]:
    """Return questions whose answer is in no chunk at all, which no search could find."""
    problems = []
    for q in questions:
        rows = conn.execute("select content from chunks where doc_id = %s", (q["doc"],))
        if not any(_plain(q["answer"]) in _plain(content) for (content,) in rows):
            problems.append(q["question"])
    return problems


def evaluate(
    conn: psycopg.Connection, embedder: Embedder, questions: list[dict], mode: str
) -> dict:
    ranks = []
    started = time.perf_counter()
    for q in questions:
        hits = search(conn, embedder, q["question"], mode, DEPTH)
        ranks.append(next((i for i, h in enumerate(hits, 1) if is_answer(h, q)), None))
    n = len(questions)
    seconds = (time.perf_counter() - started) / n
    return {
        "mode": mode,
        **{f"hit@{k}": sum(r is not None and r <= k for r in ranks) / n for k in (1, 3, 5)},
        "mrr": sum(1 / r for r in ranks if r) / n,
        "ms": seconds * 1000,
        "missed": [q["question"] for q, r in zip(questions, ranks, strict=True) if not r or r > 5],
    }


def _plain(text: str) -> str:
    return " ".join(text.lower().split())
