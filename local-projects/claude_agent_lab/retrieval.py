"""Retrieval: the "R" in RAG, written out longhand.

This is deliberately not LangChain and not a vector database. The whole of
retrieval is four steps, and they all fit in one readable file:

    1. LOAD    read the documents
    2. CHUNK   cut them into passages small enough to be precise
    3. EMBED   turn each passage into a vector of numbers
    4. SEARCH  embed the question too, return the nearest passages

A vector database (Chroma, pgvector, OpenSearch) replaces step 4 with a faster
index. It is a performance optimisation, not a new concept. With a corpus this
small, comparing against every chunk in a Python loop takes microseconds.

Two embedding backends are included so you can see that retrieval quality is a
property of the embedder, not of the LLM:

    ollama  real neural embeddings via the nomic-embed-text model you already
            have installed for the local_docs_ai project. Understands that
            "certificate region" and "ACM us-east-1" are related.
    tfidf   classic term-frequency weighting in pure Python, no dependencies
            and no model. Only matches words that literally appear.

Select with LAB_EMBEDDINGS=ollama | tfidf. Default: use ollama if it answers,
otherwise fall back to tfidf.
"""

from __future__ import annotations

import json
import math
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from common import log

CORPUS_DIR = Path(__file__).parent / "corpus"

# Chunk size is the central tuning knob of any RAG system.
# Too large: retrieval returns a wall of mostly-irrelevant text and you pay for
#            tokens that do not help. Precision drops.
# Too small: a passage loses the context that made it meaningful, e.g. a rule
#            gets separated from the reason for the rule. Recall drops.
# ~900 characters is roughly a couple of paragraphs, a reasonable default for
# prose documentation. The overlap keeps a sentence that straddles a boundary
# from being lost by both neighbours.
CHUNK_CHARS = 900
CHUNK_OVERLAP = 150

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_EMBED_MODEL = os.environ.get("LAB_EMBED_MODEL", "nomic-embed-text")


# ---------------------------------------------------------------------------
# 1. LOAD
# ---------------------------------------------------------------------------


@dataclass
class Chunk:
    doc_id: str
    title: str
    ordinal: int
    text: str

    @property
    def source(self) -> str:
        """A short, stable citation label, e.g. `02-cicd-pipelines#3`.

        Giving every chunk an identifier is what makes grounded answers
        auditable: Claude can cite it, and you can go read that exact passage
        to check whether the answer was actually supported.
        """
        return f"{self.doc_id}#{self.ordinal}"


def load_documents() -> list[tuple[str, str, str]]:
    """Return (doc_id, title, text) for every markdown file in corpus/."""
    docs = []
    for path in sorted(CORPUS_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        first_heading = next(
            (ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")),
            path.stem,
        )
        docs.append((path.stem, first_heading, text))
    return docs


# ---------------------------------------------------------------------------
# 2. CHUNK
# ---------------------------------------------------------------------------


def chunk_document(doc_id: str, title: str, text: str) -> list[Chunk]:
    """Split on paragraph boundaries, then greedily pack up to CHUNK_CHARS.

    Splitting on blank lines rather than at a fixed character offset means a
    chunk boundary never lands mid-sentence. This is the cheapest possible
    improvement over naive fixed-width slicing and it matters more than most
    embedding-model choices.
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[Chunk] = []
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        if buffer.strip():
            chunks.append(
                Chunk(doc_id, title, len(chunks) + 1, buffer.strip())
            )
        buffer = ""

    for para in paragraphs:
        if buffer and len(buffer) + len(para) + 2 > CHUNK_CHARS:
            tail = buffer[-CHUNK_OVERLAP:]
            flush()
            buffer = tail + "\n\n"
        buffer += para + "\n\n"
    flush()

    # Every chunk carries its document title. Without this, a chunk that says
    # "these services are explicitly denied" retrieved on its own gives Claude
    # no idea *what* is doing the denying.
    for chunk in chunks:
        chunk.text = f"[{title}]\n{chunk.text}"
    return chunks


def build_chunks() -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc_id, title, text in load_documents():
        chunks.extend(chunk_document(doc_id, title, text))
    return chunks


# ---------------------------------------------------------------------------
# 3. EMBED
# ---------------------------------------------------------------------------


class TfidfEmbedder:
    """Term frequency * inverse document frequency, in about 25 lines.

    Purely lexical: it scores a chunk by how many of the question's rare words
    appear in it. No model, no network, no dependencies. Ask about "the
    certificate region" and this finds nothing unless those exact words are
    present -- which is precisely the limitation neural embeddings remove.
    """

    name = "tfidf (pure Python, lexical matching only)"

    def __init__(self) -> None:
        self.vocab: dict[str, int] = {}
        self.idf: list[float] = []

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return re.findall(r"[a-z0-9_]+", text.lower())

    def fit(self, texts: list[str]) -> None:
        doc_freq: Counter[str] = Counter()
        for text in texts:
            doc_freq.update(set(self._tokenize(text)))
        self.vocab = {term: i for i, term in enumerate(sorted(doc_freq))}
        n = len(texts)
        self.idf = [0.0] * len(self.vocab)
        for term, i in self.vocab.items():
            self.idf[i] = math.log((1 + n) / (1 + doc_freq[term])) + 1.0

    def _vector(self, text: str) -> list[float]:
        counts = Counter(self._tokenize(text))
        vec = [0.0] * len(self.vocab)
        for term, count in counts.items():
            i = self.vocab.get(term)
            if i is not None:
                vec[i] = (1 + math.log(count)) * self.idf[i]
        return vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class OllamaEmbedder:
    """Real embeddings from a local model — no data leaves the machine.

    Worth noticing: the Claude API has no embeddings endpoint. Generation and
    retrieval are separate concerns and you pick each independently. Here the
    embedder is a 274 MB local model and the generator is Claude.
    """

    def __init__(self, model: str = OLLAMA_EMBED_MODEL) -> None:
        self.model = model
        self.name = f"ollama {model} (neural embeddings, runs locally)"

    def _post(self, texts: list[str]) -> list[list[float]]:
        payload = json.dumps({"model": self.model, "input": texts}).encode()
        request = urllib.request.Request(
            f"{OLLAMA_URL}/api/embed",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read())["embeddings"]

    def fit(self, texts: list[str]) -> None:
        return None

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # Batched in one request. Embedding calls are the slow part of indexing,
        # so this matters as soon as the corpus is more than a few files.
        return self._post(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._post([text])[0]

    @staticmethod
    def available() -> bool:
        try:
            urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=2)
            return True
        except (urllib.error.URLError, OSError, TimeoutError):
            return False


def pick_embedder():
    choice = os.environ.get("LAB_EMBEDDINGS", "auto").lower()
    if choice == "tfidf":
        return TfidfEmbedder()
    if choice == "ollama":
        return OllamaEmbedder()
    if OllamaEmbedder.available():
        return OllamaEmbedder()
    log("note: ollama is not responding, using the tfidf embedder instead.")
    log("      start ollama, or set LAB_EMBEDDINGS=tfidf to silence this.")
    return TfidfEmbedder()


# ---------------------------------------------------------------------------
# 4. SEARCH
# ---------------------------------------------------------------------------


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity: the angle between two vectors, ignoring length.

    Length is ignored on purpose. A long chunk and a short chunk about the same
    subject should score alike; only *direction* in the embedding space -- what
    the text is about -- should count.
    """
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class Index:
    """An in-memory vector index: a list of chunks and a list of vectors."""

    def __init__(self, chunks: list[Chunk] | None = None, embedder=None) -> None:
        self.chunks = chunks if chunks is not None else build_chunks()
        self.embedder = embedder or pick_embedder()
        texts = [c.text for c in self.chunks]
        self.embedder.fit(texts)
        self.vectors = self.embedder.embed_documents(texts)

    def describe(self) -> str:
        docs = len({c.doc_id for c in self.chunks})
        dims = len(self.vectors[0]) if self.vectors else 0
        return (
            f"{len(self.chunks)} chunks from {docs} documents | "
            f"{dims}-dimensional vectors | {self.embedder.name}"
        )

    def search(self, query: str, k: int = 4) -> list[tuple[float, Chunk]]:
        query_vector = self.embedder.embed_query(query)
        scored = [
            (cosine(query_vector, vector), chunk)
            for vector, chunk in zip(self.vectors, self.chunks)
        ]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return scored[:k]


def format_hits(hits: list[tuple[float, Chunk]]) -> str:
    """Render retrieved chunks for the model, each labelled with its source.

    The labels are not decoration. They are what lets you instruct Claude to
    cite, and what lets you verify the citation afterwards. An answer you
    cannot trace back to a passage is not meaningfully grounded.
    """
    blocks = []
    for score, chunk in hits:
        blocks.append(
            f"<passage source=\"{chunk.source}\" relevance=\"{score:.3f}\">\n"
            f"{chunk.text}\n"
            f"</passage>"
        )
    return "\n\n".join(blocks)


if __name__ == "__main__":
    # Run this file directly to inspect retrieval on its own, with no API call
    # and no key required:  python retrieval.py "why us-east-1 for the cert?"
    import sys

    query = " ".join(sys.argv[1:]) or "why does the certificate need us-east-1?"
    index = Index()
    log(index.describe())
    log(f"\nquery: {query}\n")
    for score, chunk in index.search(query, k=4):
        preview = chunk.text.replace("\n", " ")[:160]
        log(f"  {score:.3f}  {chunk.source:<28} {preview}...")
