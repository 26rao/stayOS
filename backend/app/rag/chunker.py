from __future__ import annotations

from dataclasses import dataclass

from app.rag.parser import ParsedPage


@dataclass(frozen=True)
class DocumentChunkInput:
    chunk_index: int
    page: int
    text: str
    token_count: int


def chunk_pages(
    pages: list[ParsedPage],
    *,
    target_tokens: int = 400,
    overlap_tokens: int = 60,
) -> list[DocumentChunkInput]:
    """Split extracted pages into overlapping token windows while preserving page numbers."""
    if target_tokens < 1:
        raise ValueError("target_tokens must be positive")
    effective_overlap = max(0, min(overlap_tokens, target_tokens - 1))
    step = max(1, target_tokens - effective_overlap)

    chunks: list[DocumentChunkInput] = []
    chunk_idx = 0
    for page_item in pages:
        words = page_item.text.split()
        if not words:
            continue

        start = 0
        while start < len(words):
            window = words[start : start + target_tokens]
            chunk_text = " ".join(window).strip()
            if chunk_text:
                chunks.append(
                    DocumentChunkInput(
                        chunk_index=chunk_idx,
                        page=page_item.page,
                        text=chunk_text,
                        token_count=len(window),
                    )
                )
                chunk_idx += 1
            if start + target_tokens >= len(words):
                break
            start += step

    return chunks
