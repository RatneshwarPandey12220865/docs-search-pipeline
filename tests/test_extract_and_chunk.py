from docsearch.chunk import chunk_document
from docsearch.extract import Document, Section, extract


def test_html_keeps_headings_and_drops_navigation(tmp_path):
    page = tmp_path / "a.html"
    page.write_text(
        "<title>Guide</title><nav><p>Menu</p></nav><div id=docContent><h1>Setup</h1><p>One</p>"
        "<h2>Linux <a href=#>#</a></h2><ul><li><p>Two</p></li></ul><h2>Mac</h2>"
        "<table><tr><th>k</th><td>v</td></tr></table></div><p>Footer</p>",
        encoding="utf-8",
    )
    sections = [(s.heading, s.blocks) for s in extract(page).sections]
    assert sections == [
        ("Setup", ["One"]),
        ("Setup > Linux", ["Two"]),
        ("Setup > Mac", ["k | v"]),
    ]


def test_markdown_does_not_read_code_comments_as_headings(tmp_path):
    page = tmp_path / "a.md"
    page.write_text("# Guide\nIntro\n\n```sh\n# not a heading\n\nrun\n```\n## Next\nEnd\n")
    sections = [(s.heading, s.blocks) for s in extract(page).sections]
    assert sections == [
        ("Guide", ["Intro", "```sh\n# not a heading\n\nrun\n```"]),
        ("Guide > Next", ["End"]),
    ]


def test_chunks_respect_the_limit_and_lose_no_words():
    long_block = " ".join(f"w{i}" for i in range(500))
    document = Document("T", [Section("A", ["one two", long_block]), Section("B", ["three"])])
    chunks = chunk_document(document, max_words=100, overlap=20)
    assert all(len(c.content.split()) <= 100 for c in chunks)
    assert {w for c in chunks for w in c.content.split()} == {
        "one", "two", "three", *long_block.split()
    }  # fmt: skip
    assert chunks[-1].heading == "B"
