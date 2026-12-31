"""Database connection and schema."""

import os
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector

from docsearch.embed import DIMENSIONS

SCHEMA = f"""
create table if not exists documents (
    doc_id           text primary key,
    title            text not null,
    content_hash     text not null,
    pipeline_version text not null,
    synced_at        timestamptz not null default now()
);

create table if not exists chunks (
    doc_id       text not null references documents on delete cascade,
    chunk_index  int  not null,
    heading      text not null,
    content      text not null,
    text_hash    text not null,
    embedding    vector({DIMENSIONS}) not null,
    search_text  tsvector generated always as
                 (to_tsvector('english', heading || ' ' || content)) stored,
    primary key (doc_id, chunk_index)
);

create index if not exists chunks_embedding_idx on chunks using hnsw (embedding vector_cosine_ops);
create index if not exists chunks_search_text_idx on chunks using gin (search_text);
"""


def connect(url: str | None = None) -> psycopg.Connection:
    """Connect to DATABASE_URL. The value "embedded" starts a private Postgres in .pgdata."""
    url = url or os.environ.get("DATABASE_URL", "postgresql://docs:docs@localhost:5435/docs")
    if url == "embedded":
        import pgserver

        url = pgserver.get_server(Path(".pgdata").resolve()).get_uri()
    conn = psycopg.connect(url, autocommit=True)
    conn.execute("set client_min_messages = warning")
    conn.execute("create extension if not exists vector")
    register_vector(conn)
    conn.execute(SCHEMA)
    # The index is approximate. At the default of 40 it missed passages that an exact search found.
    conn.execute("set hnsw.ef_search = 100")
    return conn
