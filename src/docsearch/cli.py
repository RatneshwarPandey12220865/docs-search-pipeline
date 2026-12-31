"""Command line entry point."""

import argparse
import logging
import sys
import time
from pathlib import Path

from docsearch import db
from docsearch.embed import LocalEmbedder
from docsearch.evaluate import check_questions, evaluate, load_questions
from docsearch.search import MODES, search
from docsearch.sync import MassDeletionError, SyncRunningError, sync


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="docsearch", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("sync", help="update the index from a folder")
    p.add_argument("folder", type=Path)
    p.add_argument("--allow-mass-delete", action="store_true")

    p = commands.add_parser("search", help="find passages")
    p.add_argument("query")
    p.add_argument("--mode", choices=MODES, default="rerank")
    p.add_argument("--limit", type=int, default=5)

    p = commands.add_parser("eval", help="measure retrieval on the test questions")
    p.add_argument("--questions", type=Path, default=Path("eval/questions.jsonl"))
    p.add_argument("--min-hit5", type=float, default=0.0, help="fail if rerank hit@5 is lower")

    args = parser.parse_args(argv)
    if args.command == "sync" and not args.folder.is_dir():
        parser.error(f"{args.folder} is not a folder")

    embedder = LocalEmbedder()
    with db.connect() as conn:
        if args.command == "sync":
            started = time.perf_counter()
            try:
                report = sync(conn, args.folder, embedder, args.allow_mass_delete)
            except (MassDeletionError, SyncRunningError) as exc:
                print(f"Stopped, nothing was changed. {exc}", file=sys.stderr)
                return 1
            print(f"{report} | {time.perf_counter() - started:.1f}s")
            return 1 if report.failed else 0

        if args.command == "search":
            for hit in search(conn, embedder, args.query, args.mode, args.limit):
                print(f"\n[{hit.score:.3f}] {hit.doc_id}  {hit.heading}")
                print(f"    {' '.join(hit.content.split())[:300]}")
            return 0

        questions = load_questions(args.questions)
        if problems := check_questions(conn, questions):
            print("No indexed passage contains the answer to:", *problems, sep="\n  ")
            return 1
        print(f"{len(questions)} questions\n{'mode':<9} hit@1  hit@3  hit@5    MRR  ms/query")
        results = {m: evaluate(conn, embedder, questions, m) for m in MODES}
        for r in results.values():
            cells = "  ".join(f"{r[f'hit@{k}']:>5.0%}" for k in (1, 3, 5))
            print(f"{r['mode']:<9} {cells}  {r['mrr']:.3f}  {r['ms']:>8.0f}")
        for r in results.values():
            for question in r["missed"]:
                print(f"missed by {r['mode']}: {question}")
        return 1 if results["rerank"]["hit@5"] < args.min_hit5 else 0


if __name__ == "__main__":
    sys.exit(main())
