"""Hybrid retrieval over the policy documents: BM25 + vectors in Qdrant, merged with reciprocal rank fusion."""

import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from qdrant_client import QdrantClient, models

from ..config import Settings
from ..textnorm import fold, stem, tokens
from ..texts import LANGUAGES, Lang
from .embeddings import Embedder, build_embedder

Mode = Literal["hybrid", "lexical", "vector"]
RRF_K = 60
# Share of the question's (idf-weighted) terms found in the best passage. Below it we say "I don't know".
# Chosen on the dev split: answerable questions start at 0.53, unrelated ones end at 0.46.
MIN_COVERAGE = 0.50

_SECTION = re.compile(r"^## (?P<id>[A-Z]+-[\d.]+) (?P<title>.+)$", re.MULTILINE)
_STOPWORDS = {stem(fold(w)) for w in ["ve", "ile", "icin", "bir", "bu", "su", "o", "da", "de", "mi", "mu", "ne", "nasil", "nedir", "neden", "hangi", "kac", "kadar", "olur", "olarak", "var", "yok", "ben", "benim", "bana", "beni", "siz", "sizin", "size", "gibi", "daha", "en", "cok", "her", "ama", "veya", "ya", "ki", "ise", "eger", "olan", "oldu", "olsa", "gerek", "gerekir", "gerekiyor", "lazim", "miyim", "misiniz", "musunuz", "midir", "acaba", "lutfen", "merhaba", "istiyorum", "edebilir", "yapabilir", "banka", "bankaniz", "zaman", "sonra", "once"]}
_STOPWORDS_EN = set(["a", "about", "after", "am", "an", "and", "any", "are", "as", "at", "be", "been", "before", "bank", "by", "can", "could", "did", "do", "does", "ever", "for", "from", "get", "had", "has", "have", "how", "i", "if", "in", "is", "it", "its", "long", "many", "me", "much", "must", "my", "need", "of", "on", "or", "our", "please", "shall", "should", "so", "take", "that", "the", "their", "them", "then", "there", "they", "this", "to", "was", "we", "what", "when", "which", "who", "will", "with", "would", "you", "your"])


@dataclass(frozen=True)
class Passage:
    id: str
    title: str
    text: str
    document: str
    kind: str


@dataclass(frozen=True)
class Retrieval:
    passages: list[Passage]
    coverage: float

    @property
    def answerable(self) -> bool:
        return bool(self.passages) and self.coverage >= MIN_COVERAGE


def load_passages(directory: Path) -> list[Passage]:
    """One passage per `## ID Title` section, so a citation always points at a whole clause."""
    passages = []
    for path in sorted(directory.glob("*.md")):
        _, front, body = path.read_text(encoding="utf-8").split("---", 2)
        meta = dict(line.split(":", 1) for line in front.strip().splitlines())
        sections = list(_SECTION.finditer(body))
        for i, match in enumerate(sections):
            end = sections[i + 1].start() if i + 1 < len(sections) else len(body)
            passages.append(Passage(match["id"], match["title"].strip(), body[match.end():end].strip(),
                                    meta["title"].strip(), meta["kind"].strip()))
    if not passages:
        raise RuntimeError(f"no policy documents in {directory}")
    return passages


def stem_en(token: str) -> str:
    """'disputes', 'disputed' and 'disputing' all become 'disput'."""
    suffix = next((s for s in ("ing", "ed", "es", "s", "e") if token.endswith(s) and len(token) - len(s) >= 3), "")
    return token.removesuffix(suffix)[:6]


def terms(text: str, lang: Lang = "tr") -> list[str]:
    if lang == "en":
        return [stem_en(t) for t in tokens(text) if len(t) > 1 and t not in _STOPWORDS_EN]
    return [s for t in tokens(text) if len(t) > 1 and (s := stem(t)) not in _STOPWORDS]


class BM25:
    def __init__(self, documents: list[list[str]], k1: float = 1.4, b: float = 0.6):
        self._k1, self._b = k1, b
        self._tf = [Counter(d) for d in documents]
        self._length = [len(d) for d in documents]
        self._avg = sum(self._length) / len(documents)
        df = Counter(t for d in self._tf for t in d)
        self.idf = {t: math.log(1 + (len(documents) - n + 0.5) / (n + 0.5)) for t, n in df.items()}
        self.unseen_idf = math.log(1 + (len(documents) + 0.5) / 0.5)

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, length in zip(self._tf, self._length, strict=True):
            norm = self._k1 * (1 - self._b + self._b * length / self._avg)
            out.append(sum(self.idf[t] * tf[t] * (self._k1 + 1) / (tf[t] + norm) for t in set(query) if t in tf))
        return out

    def coverage(self, query: list[str], index: int) -> float:
        weights = {t: self.idf.get(t, self.unseen_idf) for t in set(query)}
        total = sum(weights.values())
        return sum(w for t, w in weights.items() if t in self._tf[index]) / total if total else 0.0


class PolicyBook:
    """The clauses in one language, with an index of their own."""

    def __init__(self, passages: list[Passage], embedder: Embedder, qdrant: QdrantClient, lang: Lang):
        self.passages, self.embedder, self._qdrant, self._lang = passages, embedder, qdrant, lang
        self.by_id = {p.id: p for p in passages}
        self._collection = f"policies_{lang}"
        # Titles carry most of the topic, so they are indexed twice.
        self._bm25 = BM25([terms(f"{p.title} {p.title} {p.document} {p.text}", lang) for p in passages])
        self._index()

    def _index(self) -> None:
        if self._qdrant.collection_exists(self._collection):
            self._qdrant.delete_collection(self._collection)
        self._qdrant.create_collection(
            self._collection, vectors_config=models.VectorParams(size=self.embedder.dimensions, distance=models.Distance.COSINE))
        vectors = self.embedder.embed([f"{p.title}. {p.text}" for p in self.passages])
        self._qdrant.upsert(self._collection, [
            models.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, p.id)), vector=v.tolist(), payload={"index": i, "kind": p.kind})
            for i, (p, v) in enumerate(zip(self.passages, vectors, strict=True))])

    def search(self, question: str, limit: int = 4, mode: Mode = "hybrid") -> Retrieval:
        query = terms(question, self._lang)
        lexical = self._bm25.scores(query)
        by_bm25 = [i for i in sorted(range(len(lexical)), key=lexical.__getitem__, reverse=True) if lexical[i] > 0][:10]
        hits = self._qdrant.query_points(self._collection, query=self.embedder.embed([question])[0].tolist(), limit=10).points
        by_vector = [h.payload["index"] for h in hits]

        fused: Counter[int] = Counter()
        rankings = {"hybrid": (by_bm25, by_vector), "lexical": (by_bm25,), "vector": (by_vector,)}[mode]
        for ranking in rankings:
            for rank, index in enumerate(ranking):
                fused[index] += 1 / (RRF_K + rank + 1)
        best = [i for i, _ in fused.most_common(limit)]
        coverage = max((self._bm25.coverage(query, i) for i in best), default=0.0)
        return Retrieval([self.passages[i] for i in best], coverage)


class PolicyStore:
    """The same clauses in every language. Clause ids are shared, so a citation works in both."""

    def __init__(self, settings: Settings, embedder: Embedder | None = None):
        self.embedder = embedder or build_embedder(settings)
        qdrant = QdrantClient(url=settings.qdrant_url) if settings.qdrant_url else QdrantClient(":memory:")
        folders = {"tr": settings.policies_dir, "en": settings.policies_dir / "en"}
        self.books = {lang: PolicyBook(load_passages(folders[lang]), self.embedder, qdrant, lang) for lang in LANGUAGES}
        self.passages, self.by_id = self.books["tr"].passages, self.books["tr"].by_id

    def search(self, question: str, limit: int = 4, mode: Mode = "hybrid", lang: Lang = "tr") -> Retrieval:
        found = self.books[lang].search(question, limit, mode)
        if found.answerable:
            return found
        # People may read the page in one language and write in the other.
        for other in (book for key, book in self.books.items() if key != lang):
            if (hits := other.search(question, limit, mode)).answerable:
                return Retrieval([self.books[lang].by_id[p.id] for p in hits.passages], hits.coverage)
        return found
