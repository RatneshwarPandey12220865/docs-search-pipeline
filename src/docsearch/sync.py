"""Bring the index in line with a folder of documents, doing only the necessary work."""

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from docsearch.chunk import MAX_WORDS, OVERLAP_WORDS, Chunk, chunk_document
from docsearch.embed import Embedder
from docsearch.extract import EXTRACTORS, Document, extract

log = logging.getLogger(__name__)

# Increase this when extraction or chunking changes, so every document is processed again.
CODE_VERSION = 1


class SyncRunningError(RuntimeError):
    """Another sync holds the lock."""


class MassDeletionError(RuntimeError):
    """Most documents have disappeared, which usually means a wrong path."""


@dataclass
class Report:
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    chunks_embedded: int = 0
    chunks_reused: int = 0

    def __str__(self) -> str:
        parts = [f"{n} {len(getattr(self, n))}" for n in ("new", "changed", "unchanged", "deleted")]
        if self.failed:
            parts.append(f"FAILED {len(self.failed)}")
        return (
            f"documents: {', '.join(parts)} | "
            f"chunks: embedded {self.chunks_embedded}, reused {self.chunks_reused}"
        )


def sync(
    conn: psycopg.Connection, folder: Path, embedder: Embedder, allow_mass_delete: bool = False
) -> Report:
    version = f"{embedder.name}|{MAX_WORDS}|{OVERLAP_WORDS}|{CODE_VERSION}"
    files = {
        p.relative_to(folder).as_posix(): p
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p.suffix.lower() in EXTRACTORS
    }
    report = Report()
    # One sync at a time. Postgres also releases the lock if this process dies.
    [locked] = conn.execute("select pg_try_advisory_lock(hashtext('docsearch.sync'))").fetchone()
    if not locked:
        raise SyncRunningError("Another sync is already running on this database.")
    try:
        indexed = {
            doc_id: (content_hash, pipeline_version)
            for doc_id, content_hash, pipeline_version in conn.execute(
                "select doc_id, content_hash, pipeline_version from documents"
            )
        }
        gone = sorted(indexed.keys() - files.keys())
        if len(gone) * 2 > len(indexed) and not allow_mass_delete:
            raise MassDeletionError(
                f"{len(gone)} of {len(indexed)} documents are missing from {folder}. "
                "If that is intended, run again with --allow-mass-delete."
            )

        for doc_id, path in files.items():
            try:
                document = extract(path)
            except Exception:
                # Keep the old version searchable. One broken file must not stop the rest.
                log.exception("could not read %s", doc_id)
                report.failed.append(doc_id)
                continue
            content_hash = hash_document(document)
            if indexed.get(doc_id) == (content_hash, version):
                report.unchanged.append(doc_id)
                continue
            _replace(conn, doc_id, document, content_hash, version, embedder, report)
            (report.changed if doc_id in indexed else report.new).append(doc_id)

        if gone:
            conn.execute("delete from documents where doc_id = any(%s)", (gone,))  # and chunks
            report.deleted = gone
    finally:
        conn.execute("select pg_advisory_unlock(hashtext('docsearch.sync'))")
    return report


def hash_document(document: Document) -> str:
    """Hash the extracted text, not the file, so a new page footer does not count as a change."""
    digest = hashlib.sha256(document.title.encode())
    for section in document.sections:
        for part in (section.heading, *section.blocks):
            digest.update(b"\0" + part.encode())
    return digest.hexdigest()


def _replace(
    conn: psycopg.Connection,
    doc_id: str,
    document: Document,
    content_hash: str,
    version: str,
    embedder: Embedder,
    report: Report,
) -> None:
    chunks = chunk_document(document)
    hashes = [_text_hash(embedder.name, c) for c in chunks]

    # An edit usually touches a few chunks. Keep the embeddings of the others.
    vectors = dict(
        conn.execute("select text_hash, embedding from chunks where doc_id = %s", (doc_id,))
    )
    missing = {h: c.embedding_text for h, c in zip(hashes, chunks, strict=True) if h not in vectors}
    vectors.update(zip(missing, embedder.embed(list(missing.values())), strict=True))
    report.chunks_embedded += len(missing)
    report.chunks_reused += len(chunks) - len(missing)

    # Embedding is done before the transaction opens. Searches see the old version of the
    # document or the new one, never a mixture.
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("delete from documents where doc_id = %s", (doc_id,))
        cur.execute(
            "insert into documents (doc_id, title, content_hash, pipeline_version) "
            "values (%s, %s, %s, %s)",
            (doc_id, document.title, content_hash, version),
        )
        cur.executemany(
            "insert into chunks (doc_id, chunk_index, heading, content, text_hash, embedding) "
            "values (%s, %s, %s, %s, %s, %s)",
            [
                (doc_id, i, c.heading, c.content, h, vectors[h])
                for i, (c, h) in enumerate(zip(chunks, hashes, strict=True))
            ],
        )


def _text_hash(model: str, chunk: Chunk) -> str:
    return hashlib.sha256(f"{model}\0{chunk.embedding_text}".encode()).hexdigest()
