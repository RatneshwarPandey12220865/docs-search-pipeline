"""Turn a file into sections: a heading path and the text blocks under it."""

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Section:
    heading: str
    blocks: list[str] = field(default_factory=list)


@dataclass
class Document:
    title: str
    sections: list[Section]


class _Builder:
    """Collects blocks under the current heading path, such as "Indexes > B-Tree"."""

    def __init__(self, title: str):
        self.title = title
        self.path: list[tuple[int, str]] = []
        self.sections = [Section(title)]

    def heading(self, level: int, text: str) -> None:
        self.path = [p for p in self.path if p[0] < level] + [(level, text)]
        self.sections.append(Section(" > ".join(t for _, t in self.path)))

    def block(self, text: str) -> None:
        if text.strip():
            self.sections[-1].blocks.append(text.strip())

    def build(self) -> Document:
        return Document(self.title, [s for s in self.sections if s.blocks])


def extract(path: Path) -> Document:
    return EXTRACTORS[path.suffix.lower()](path)


def _html(path: Path) -> Document:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    title = _squash(soup.title.get_text()) if soup.title else path.stem
    # Use the main content if the page marks it, to leave out menus and footers.
    root = soup.find(id="docContent") or soup.find("main") or soup.body or soup
    for junk in root.select("script, style, nav, .navheader, .navfooter, .toc"):
        junk.decompose()

    headings, blocks = ["h1", "h2", "h3", "h4", "h5"], ["p", "pre", "li", "dt", "tr"]
    out = _Builder(title)
    for element in root.find_all(headings + blocks):
        if element.find_parent(blocks):
            continue  # already part of the enclosing block
        if element.name in headings:
            # Permalink markers are not part of the heading.
            out.heading(int(element.name[1]), _squash(element.get_text()).rstrip(" #¶"))
        elif element.name == "pre":
            out.block(element.get_text())
        elif element.name == "tr":
            out.block(" | ".join(_squash(c.get_text()) for c in element.find_all(["td", "th"])))
        else:
            out.block(_squash(element.get_text()))
    return out.build()


def _markdown(path: Path) -> Document:
    text = path.read_text(encoding="utf-8")
    first = re.search(r"^# +(.+)$", text, re.MULTILINE)
    out = _Builder(first.group(1).strip() if first else path.stem)
    paragraph: list[str] = []
    fence = None
    for line in [*text.splitlines(), ""]:
        marker = re.match(r"\s*(```|~~~)", line)
        if marker and fence in (None, marker.group(1)):
            fence = None if fence else marker.group(1)
            paragraph.append(line)
            continue
        heading = None if fence else re.match(r"(#{1,5}) +(.+?)[ #]*$", line)
        if heading or (not fence and not line.strip()):
            out.block("\n".join(paragraph))
            paragraph = []
            if heading:
                out.heading(len(heading.group(1)), heading.group(2))
        else:
            paragraph.append(line)
    out.block("\n".join(paragraph))
    return out.build()


def _text(path: Path) -> Document:
    out = _Builder(path.stem)
    for paragraph in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
        out.block(paragraph)
    return out.build()


def _pdf(path: Path) -> Document:
    from pypdf import PdfReader

    out = _Builder(path.stem)
    for number, page in enumerate(PdfReader(path).pages, start=1):
        out.heading(1, f"{path.stem}, page {number}")
        out.block(_squash(page.extract_text()))
    return out.build()


def _squash(text: str) -> str:
    return " ".join(text.split())


EXTRACTORS = {
    ".html": _html,
    ".htm": _html,
    ".md": _markdown,
    ".txt": _text,
    ".pdf": _pdf,
}
