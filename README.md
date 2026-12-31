# Documentation search: an index that stays up to date

**Keep a searchable index of documentation in step with the files, and measure how well it finds the right passage.**

Point it at a folder of HTML, Markdown, text or PDF files. Each sync processes only what is new or changed, and removes what is gone. Everything runs locally: no API key and no cost per document.

## How it works

```mermaid
flowchart LR
    files[Documents] --> extract[Extract text<br/>and headings] --> hash{Content hash<br/>changed?}
    hash -->|no| skip[Skip]
    hash -->|yes| chunk[Split into passages] --> embed[Embed new passages only] --> pg[(Postgres<br/>with pgvector)]
    files -. file is gone .-> remove[Remove its passages] --> pg
    question[Question] --> top[30 nearest passages] --> rerank[Rerank] --> answer[Best passages]
    pg --> top
```

| Step | Where |
| --- | --- |
| Extract text and headings | [src/docsearch/extract.py](src/docsearch/extract.py) |
| Split into passages | [src/docsearch/chunk.py](src/docsearch/chunk.py) |
| Work out what changed and update the index | [src/docsearch/sync.py](src/docsearch/sync.py) |
| Search | [src/docsearch/search.py](src/docsearch/search.py) |
| Measure | [src/docsearch/evaluate.py](src/docsearch/evaluate.py), [eval/questions.jsonl](eval/questions.jsonl) |

## Run it

```sh
docker compose up -d
pip install -e ".[dev]"
docsearch sync corpus
docsearch search "Do readers and writers block each other?"
docsearch eval
```

**Without Docker**, on Python 3.11 or 3.12, use a Postgres that comes as a Python package:

```sh
pip install -e ".[dev,embedded]"
export DATABASE_URL=embedded        # PowerShell: $env:DATABASE_URL = "embedded"
docsearch sync corpus
```

The first sync downloads the embedding model (67 MB). The first reranked search downloads the reranking model (about 80 MB).

To see incremental updates, edit, add or delete a file in `corpus`, and run `docsearch sync corpus` again.

## How updates stay correct

- **Only changes are processed.** The hash covers the extracted text, so a new page footer does not count as a change.
- **Only changed passages are embedded.** The rest of an edited document keeps its embeddings.
- **Each document is swapped in one transaction.** A search sees the old version or the new one, never a mixture.
- **Deleted files disappear from search.** If more than half of the documents are missing, the sync stops, because that usually means a wrong path.
- **A broken file does not stop the sync.** Its last good version stays searchable, and the command exits with an error.
- **New settings trigger a rebuild.** The model name and passage size are stored with each document.

## Retrieval quality

30 questions about 28 pages of the PostgreSQL 18 manual (499 passages). The questions use everyday wording, not the manual's. A result counts only if the passage contains the answer. The right page alone is not enough.

| Search mode | Hit@1 | Hit@3 | Hit@5 | MRR |
| --- | --- | --- | --- | --- |
| Keyword (Postgres full-text search) | 10% | 33% | 47% | 0.265 |
| Vector | 37% | 57% | 67% | 0.496 |
| Hybrid (keyword and vector, combined by rank) | 43% | 63% | 70% | 0.532 |
| **Vector, then rerank (default)** | **53%** | **73%** | **73%** | **0.621** |

Hit@5 is the share of questions with a correct passage in the first five results. MRR is higher when the correct passage is nearer the top.

With 30 questions, one question is worth 3 points, so small differences mean little.

I also tried these changes, using vector search without the index:

| Change | Hit@1 | Hit@5 | Kept? |
| --- | --- | --- | --- |
| Passages of 220 words, with the heading path | 23% | 73% | Starting point |
| Add the instruction the model's authors recommend for questions | 37% | 67% | Yes, for the better first result |
| Same, with passages of 110 words | 30% | 57% | No |
| Same, without the heading path | 33% | 60% | No |

## Decisions

| Choice | Why | Instead of |
| --- | --- | --- |
| pgvector in Postgres | Documents, passages and vectors change in one transaction | A separate vector database, which can drift from the documents |
| A small local model (bge-small, 384 dimensions) | Free, private and repeatable, so CI can run the evaluation | A hosted embedding API |
| Passages follow headings | A passage covers one topic, and its heading adds context | Cutting every N characters |
| Vector search, then rerank | Vector search finds the right page. A model that reads the question and passage together picks the right part of it. It is slower, so `--mode hybrid` is there when speed matters more | Vector search alone |

## What broke, and the fix

- **The index lost correct answers.** Vector search scored lower through the index than with an exact scan (hit@5 of 63% and 67%). An HNSW index is approximate, and the default search depth of 40 skipped a correct passage. Raising `hnsw.ef_search` to 100 matched the exact scan.
- **A second sync hung without a word.** It was waiting for the first one's lock. It now stops at once and says why.
- **My first theory about poor results was wrong.** The right page was usually found, but the wrong passage. I blamed the heading text shared by every passage on a page. Removing it made the results worse, so it stayed, and I added reranking.

## Numbers

Measured on a Windows laptop (8 threads, 14 GB RAM, no GPU).

| Measure | Result |
| --- | --- |
| Embed all 499 passages | 72 s |
| Sync with nothing changed | 1.6 s |
| Sync after editing 2 pages, adding 1 and deleting 1 | 5.8 s, with 5 passages embedded and 35 reused |
| One search | 0.04 s for vector or hybrid, about 3 s with reranking |
| Cost | Nothing |

## Limits

- Scanned PDFs have no text to extract, so they need OCR first.
- Changing to a model with a different vector size means recreating the `chunks` table.
- I wrote the test questions myself. Questions from real users would be a better test.
- The Docker Compose file has not been run yet. CI uses the same Postgres image, started by GitHub Actions.

The sample pages in `corpus/postgresql` are from the [PostgreSQL 18 documentation](https://www.postgresql.org/docs/18/), © The PostgreSQL Global Development Group, used under the [PostgreSQL License](https://www.postgresql.org/about/licence/). The full notice is in [corpus/COPYRIGHT](corpus/COPYRIGHT).
