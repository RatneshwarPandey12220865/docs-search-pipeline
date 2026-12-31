"""Split sections into passages small enough for the embedding model."""

from collections.abc import Iterator
from dataclasses import dataclass

from docsearch.extract import Document

# The model reads at most 512 tokens. Technical text runs to about 1.5-2 tokens per word.
MAX_WORDS = 220
OVERLAP_WORDS = 40


@dataclass(frozen=True)
class Chunk:
    heading: str
    content: str

    @property
    def embedding_text(self) -> str:
        """The heading gives context that the passage itself often lacks."""
        return f"{self.heading}\n{self.content}"


def chunk_document(
    document: Document, max_words: int = MAX_WORDS, overlap: int = OVERLAP_WORDS
) -> list[Chunk]:
    """Pack whole blocks together and never cross a section boundary."""
    return [
        Chunk(section.heading, content)
        for section in document.sections
        for content in _pack(section.blocks, max_words, overlap)
    ]


def _pack(blocks: list[str], max_words: int, overlap: int) -> Iterator[str]:
    current: list[str] = []
    size = 0
    for block in blocks:
        for piece in _split_long(block, max_words, overlap):
            words = len(piece.split())
            if current and size + words > max_words:
                yield "\n".join(current)
                current, size = [], 0
            current.append(piece)
            size += words
    if current:
        yield "\n".join(current)


def _split_long(block: str, max_words: int, overlap: int) -> Iterator[str]:
    """Only a block that is too long by itself is cut, with overlap between the parts."""
    words = block.split()
    if len(words) <= max_words:
        yield block
        return
    step = max_words - overlap
    for start in range(0, len(words) - overlap, step):
        yield " ".join(words[start : start + max_words])
