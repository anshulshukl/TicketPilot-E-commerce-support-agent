"""Lightweight pure-Python BM25 retriever over Markdown policy documents."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ticketpilot.tools.schemas import PolicySnippet

TOKEN_RE = re.compile(r"[a-z0-9_]+")

HINGLISH_SYNONYMS: dict[str, list[str]] = {
    "paise": ["refund", "money"],
    "wapas": ["refund", "return"],
    "kharab": ["damaged", "broken"],
    "toota": ["damaged", "broken"],
    "galat": ["wrong"],
    "kho": ["lost"],
    "gaya": ["lost"],
    "kab": ["when", "timeline", "refund"],
    "kahan": ["shipping", "tracking", "status"],
    "aaya": ["delivery", "shipping"],
    "nahi": ["not", "delayed", "lost"],
    "aadha": ["partially_shipped", "split"],
    "ruko": ["cancel"],
    "hatana": ["cancel"],
}


def _tokenize(text: str) -> list[str]:
    base_tokens = TOKEN_RE.findall(text.lower())
    expanded: list[str] = []
    for tok in base_tokens:
        expanded.append(tok)
        if tok in HINGLISH_SYNONYMS:
            expanded.extend(HINGLISH_SYNONYMS[tok])
    return expanded


@dataclass(frozen=True, slots=True)
class PolicyChunk:
    source_file: str
    section: str
    content: str
    tokens: list[str]


class BM25PolicyIndex:
    """In-memory BM25 index over Markdown sections in /policies."""

    def __init__(self, policies_dir: Path, k1: float = 1.5, b: float = 0.75) -> None:
        self.policies_dir = policies_dir
        self.k1 = k1
        self.b = b
        self.chunks: list[PolicyChunk] = self._load_chunks()
        self.doc_freqs: Counter[str] = Counter()
        for chunk in self.chunks:
            self.doc_freqs.update(set(chunk.tokens))
        self.avg_doc_len = (
            sum(len(c.tokens) for c in self.chunks) / len(self.chunks) if self.chunks else 1.0
        )

    def _load_chunks(self) -> list[PolicyChunk]:
        chunks: list[PolicyChunk] = []
        if not self.policies_dir.exists():
            return chunks

        for md_path in sorted(self.policies_dir.glob("*.md")):
            raw = md_path.read_text(encoding="utf-8")
            doc_title = md_path.stem.replace("_", " ").title()
            current_section = "Overview"
            buffer: list[str] = []

            for line in raw.splitlines():
                if line.startswith("# "):
                    doc_title = line[2:].strip()
                elif line.startswith("## "):
                    if buffer:
                        text = "\n".join(buffer).strip()
                        if text:
                            chunks.append(
                                PolicyChunk(
                                    source_file=md_path.name,
                                    section=f"{doc_title} > {current_section}",
                                    content=text,
                                    tokens=_tokenize(f"{doc_title} {current_section} {text}"),
                                )
                            )
                        buffer = []
                    current_section = line[3:].strip()
                else:
                    buffer.append(line)

            if buffer:
                text = "\n".join(buffer).strip()
                if text:
                    chunks.append(
                        PolicyChunk(
                            source_file=md_path.name,
                            section=f"{doc_title} > {current_section}",
                            content=text,
                            tokens=_tokenize(f"{doc_title} {current_section} {text}"),
                        )
                    )
        return chunks

    def search(self, query: str, top_k: int = 3) -> list[PolicySnippet]:
        """Rank policy chunks for the query using Okapi BM25."""
        if not self.chunks:
            return []

        q_tokens = _tokenize(query)
        if not q_tokens:
            return []

        n_docs = len(self.chunks)
        scored: list[tuple[float, PolicyChunk]] = []

        for chunk in self.chunks:
            tf = Counter(chunk.tokens)
            doc_len = len(chunk.tokens) or 1
            score = 0.0
            for term in q_tokens:
                df = self.doc_freqs.get(term, 0)
                if df == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                denom = freq + self.k1 * (1.0 - self.b + self.b * (doc_len / self.avg_doc_len))
                score += idf * ((freq * (self.k1 + 1.0)) / denom)
            if score > 0.0:
                scored.append((score, chunk))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            PolicySnippet(
                source_file=chunk.source_file,
                section=chunk.section,
                score=round(score, 4),
                content=chunk.content,
            )
            for score, chunk in scored[:top_k]
        ]
