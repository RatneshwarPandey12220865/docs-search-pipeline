"""Download the sample corpus: a few chapters of the PostgreSQL 18 manual."""

import time
import urllib.request
from pathlib import Path

PAGES = """
transaction-iso explicit-locking mvcc-intro routine-vacuuming using-explain planner-stats
populate indexes-types indexes-multicolumn indexes-partial indexes-index-only-scans
wal-intro wal-configuration logical-replication-publication warm-standby
continuous-archiving backup-dump ddl-partitioning ddl-generated-columns ddl-rowsecurity
queries-with tutorial-window datatype-json textsearch-indexes storage-toast pgtrgm
sql-merge sql-copy
""".split()

TARGET = Path(__file__).resolve().parents[1] / "corpus" / "postgresql"


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for page in PAGES:
        url = f"https://www.postgresql.org/docs/18/{page}.html"
        request = urllib.request.Request(url, headers={"User-Agent": "docsearch-demo/0.1"})
        with urllib.request.urlopen(request, timeout=30) as response:
            (TARGET / f"{page}.html").write_bytes(response.read())
        print(page)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
