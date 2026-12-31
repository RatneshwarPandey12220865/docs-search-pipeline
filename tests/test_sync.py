import pytest

from docsearch import db
from docsearch import sync as sync_module
from docsearch.search import search
from docsearch.sync import MassDeletionError, SyncRunningError, sync


@pytest.fixture
def folder(tmp_path):
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.md").write_text(f"# {name}\nabout {name}\n## Extra\nmore {name}\n")
    return tmp_path


def doc_ids(conn):
    rows = conn.execute("select distinct doc_id from chunks order by 1")
    return [r[0] for r in rows]


def test_second_sync_does_nothing(conn, embedder, folder):
    assert len(sync(conn, folder, embedder).new) == 3
    embedder.embedded.clear()
    report = sync(conn, folder, embedder)
    assert len(report.unchanged) == 3
    assert embedder.embedded == []


def test_only_the_changed_passage_is_embedded(conn, embedder, folder):
    sync(conn, folder, embedder)
    embedder.embedded.clear()
    (folder / "a.md").write_text("# a\nabout a\n## Extra\nrewritten\n")
    report = sync(conn, folder, embedder)
    assert report.changed == ["a.md"]
    assert embedder.embedded == ["a > Extra\nrewritten"]
    contents = [r[0] for r in conn.execute("select content from chunks where doc_id = 'a.md'")]
    assert sorted(contents) == ["about a", "rewritten"]


def test_deleted_document_disappears(conn, embedder, folder):
    sync(conn, folder, embedder)
    (folder / "b.md").unlink()
    assert sync(conn, folder, embedder).deleted == ["b.md"]
    assert doc_ids(conn) == ["a.md", "c.md"]


def test_empty_folder_does_not_wipe_the_index(conn, embedder, folder, tmp_path):
    sync(conn, folder, embedder)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(MassDeletionError):
        sync(conn, empty, embedder)
    assert len(doc_ids(conn)) == 3
    sync(conn, empty, embedder, allow_mass_delete=True)
    assert doc_ids(conn) == []


def test_second_sync_at_the_same_time_stops(conn, embedder, folder):
    with db.connect() as other:
        other.execute("select pg_advisory_lock(hashtext('docsearch.sync'))")
        with pytest.raises(SyncRunningError):
            sync(conn, folder, embedder)


def test_unreadable_file_keeps_its_old_version(conn, embedder, folder):
    sync(conn, folder, embedder)
    (folder / "a.md").write_bytes(b"\xff\xfe broken")
    report = sync(conn, folder, embedder)
    assert report.failed == ["a.md"]
    assert doc_ids(conn) == ["a.md", "b.md", "c.md"]


def test_new_pipeline_version_processes_everything_again(conn, embedder, folder, monkeypatch):
    sync(conn, folder, embedder)
    monkeypatch.setattr(sync_module, "CODE_VERSION", 99)
    assert len(sync(conn, folder, embedder).changed) == 3


@pytest.mark.parametrize("mode", ["vector", "keyword", "hybrid", "rerank"])
def test_search_modes(conn, embedder, folder, mode):
    sync(conn, folder, embedder)
    query = "b\nabout b"
    assert search(conn, embedder, query, mode, 3)[0].content == "about b"
