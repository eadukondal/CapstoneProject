"""Policy retrieval (RAG) over synthetic policy documents.

Documents are chunked by markdown section. A lightweight TF-IDF-style
lexical index ranks chunks; every hit carries document/version/section/
chunk citations. When the best score is below the configured threshold
the tool explicitly abstains — the system never invents policy text.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .. import config
from ..schemas import (
    PolicyCitation,
    PolicyRetrievalResult,
)

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


@dataclass
class _Chunk:
    document: str
    version: str
    section: str
    chunk_id: str
    text: str
    tf: dict[str, float] = field(default_factory=dict)


def _parse_doc(path: Path) -> list[_Chunk]:
    raw = path.read_text(encoding="utf-8")
    m = re.search(r"Document-ID:\s*(\S+)\s*\|\s*Version:\s*(\S+)", raw)
    doc_id = m.group(1) if m else path.stem
    version = m.group(2) if m else "unknown"
    chunks: list[_Chunk] = []
    parts = re.split(r"(?m)^##\s+", raw)
    for idx, part in enumerate(parts):
        part = part.strip()
        if not part:
            continue
        first_nl = part.find("\n")
        title = part[:first_nl].strip() if first_nl > 0 else f"part-{idx}"
        section = title if title.lower().startswith("section") else (
            "header" if idx == 0 else title
        )
        chunks.append(
            _Chunk(
                document=doc_id,
                version=version,
                section=section,
                chunk_id=f"{doc_id}@{version}#{idx}",
                text=part,
            )
        )
    return chunks


class PolicyIndex:
    """In-memory TF-IDF index over the policy directory."""

    def __init__(self, policy_dir: Optional[Path] = None) -> None:
        policy_dir = policy_dir or config.POLICY_DIR
        self.chunks: list[_Chunk] = []
        for path in sorted(policy_dir.glob("*.md")):
            self.chunks.extend(_parse_doc(path))
        self._df: dict[str, int] = {}
        for ch in self.chunks:
            toks = _tokens(ch.text)
            counts: dict[str, int] = {}
            for t in toks:
                counts[t] = counts.get(t, 0) + 1
            ch.tf = {t: c / len(toks) for t, c in counts.items()} if toks else {}
            for t in set(toks):
                self._df[t] = self._df.get(t, 0) + 1

    def _idf(self, term: str) -> float:
        n = max(len(self.chunks), 1)
        return math.log((1 + n) / (1 + self._df.get(term, 0))) + 1.0

    def _vec(self, tf: dict[str, float]) -> dict[str, float]:
        return {t: v * self._idf(t) for t, v in tf.items()}

    @staticmethod
    def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
        if not a or not b:
            return 0.0
        dot = sum(v * b.get(t, 0.0) for t, v in a.items())
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
        return dot / (na * nb) if na and nb else 0.0

    def search(self, query: str, top_k: int,
               threshold: float) -> PolicyRetrievalResult:
        if not self.chunks:
            return PolicyRetrievalResult(
                abstained=True,
                reason="policy index is empty — no policy documents loaded",
            )
        qtoks = _tokens(query)
        if not qtoks:
            return PolicyRetrievalResult(
                abstained=True, reason="empty or non-lexical query"
            )
        counts: dict[str, int] = {}
        for t in qtoks:
            counts[t] = counts.get(t, 0) + 1
        qtf = {t: c / len(qtoks) for t, c in counts.items()}
        qv = self._vec(qtf)

        scored = sorted(
            (
                (self._cosine(qv, self._vec(ch.tf)), ch)
                for ch in self.chunks
            ),
            key=lambda sc: sc[0],
            reverse=True,
        )
        best = scored[0][0] if scored else 0.0
        if best < threshold:
            return PolicyRetrievalResult(
                abstained=True,
                reason=(
                    f"no policy passage scored above threshold "
                    f"({best:.3f} < {threshold}) — abstaining"
                ),
            )
        citations = [
            PolicyCitation(
                document=ch.document,
                version=ch.version,
                section=ch.section,
                chunk_id=ch.chunk_id,
                excerpt=ch.text[:400],
                score=round(score, 4),
            )
            for score, ch in scored[:top_k]
        ]
        return PolicyRetrievalResult(abstained=False, citations=citations)


_INDEX: Optional[PolicyIndex] = None


def _index() -> PolicyIndex:
    global _INDEX
    if _INDEX is None:
        _INDEX = PolicyIndex()
    return _INDEX


def reset_index() -> None:
    """Test hook."""
    global _INDEX
    _INDEX = None


def retrieve_policy(query: str,
                    top_k: Optional[int] = None) -> PolicyRetrievalResult:
    """Tool 6 — policy RAG with citations or explicit abstention."""
    return _index().search(
        query,
        top_k=top_k or config.POLICY_TOP_K,
        threshold=config.POLICY_SCORE_THRESHOLD,
    )
