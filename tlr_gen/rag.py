"""ChromaDB index and semantic retrieval for SAP chunks and table outputs.

Naming:
  collections  csr-<source-slug>-<content-hash>-<sap|tbl>-<oai|loc>
  SAP chunks   sap:<source-slug>:p<page>:c<n>          e.g. sap:zvt-301-sap:p003:c01
  tables       tbl:<number>:<source-slug>:p<page>      e.g. tbl:14.2.1:zvt-301-tables:p003
The hash makes re-indexing idempotent, and the backend suffix keeps embedding spaces separate.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Iterable

import chromadb

from .pdf_reader import TableOutput, TextChunk

OPENAI_EMBED_MODEL = "text-embedding-3-small"
MAX_EMBED_CHARS = 6000
BATCH = 64


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:20].strip("-") or "doc"


def _digest(parts: Iterable[str]) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p.encode("utf-8"))
    return h.hexdigest()[:8]


class Embedder:
    """OpenAI/Azure embeddings when credentials exist, else Chroma's local ONNX MiniLM model."""

    def __init__(self, backend: str = "auto"):
        has_remote = bool(os.getenv("OPENAI_API_KEY") or os.getenv("AZURE_OPENAI_ENDPOINT"))
        self.backend = "openai" if backend == "openai" or (backend == "auto" and has_remote) else "local"
        self.tag = "oai" if self.backend == "openai" else "loc"
        if self.backend == "openai":
            if os.getenv("AZURE_OPENAI_ENDPOINT"):
                from openai import AzureOpenAI

                self._client = AzureOpenAI(
                    api_key=os.environ["AZURE_OPENAI_API_KEY"],
                    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-06-01"),
                    azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
                )
                self._model = os.environ["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"]
            else:
                from openai import OpenAI

                self._client = OpenAI()
                self._model = os.getenv("OPENAI_EMBED_MODEL", OPENAI_EMBED_MODEL)
        else:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

            self._local = DefaultEmbeddingFunction()

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.backend == "local":
            return [[float(x) for x in v] for v in self._local(texts)]
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH):
            resp = self._client.embeddings.create(model=self._model, input=texts[i : i + BATCH])
            out += [d.embedding for d in resp.data]
        return out


class RagStore:
    def __init__(self, persist_dir: str | Path, embedder: Embedder):
        self.client = chromadb.PersistentClient(path=str(persist_dir))
        self.embedder = embedder
        self.sap = None
        self.tbl = None
        self._tables: dict[str, TableOutput] = {}

    def _collection(self, name: str):
        return self.client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"}, embedding_function=None)

    def _fill(self, col, ids, docs, metas) -> None:
        if col.count() != len(ids):
            col.upsert(ids=ids, documents=docs, metadatas=metas, embeddings=self.embedder.embed(docs))

    def index_sap(self, chunks: list[TextChunk]) -> None:
        if not chunks:
            return
        slug = _slug(chunks[0].source)
        self.sap = self._collection(f"csr-{slug}-{_digest(c.text for c in chunks)}-sap-{self.embedder.tag}")
        ids, docs, metas, seen = [], [], [], {}
        for c in chunks:
            n = seen[c.page] = seen.get(c.page, 0) + 1
            ids.append(f"sap:{_slug(c.source)}:p{c.page:03d}:c{n:02d}")
            docs.append(c.text)
            metas.append({"type": "sap", "source": c.source, "page": c.page})
        self._fill(self.sap, ids, docs, metas)

    def index_tables(self, tables: list[TableOutput]) -> None:
        if not tables:
            return
        slug = _slug(tables[0].source)
        self.tbl = self._collection(f"csr-{slug}-{_digest(t.text for t in tables)}-tbl-{self.embedder.tag}")
        ids, docs, metas = [], [], []
        for t in tables:
            tid = f"tbl:{t.number}:{_slug(t.source)}:p{t.pages[0]:03d}"
            self._tables[tid] = t
            ids.append(tid)
            docs.append(f"{t.kind} {t.number}: {t.title}\n{t.text[:MAX_EMBED_CHARS]}")
            metas.append({
                "type": t.kind.lower(), "number": t.number, "title": t.title,
                "source": t.source, "pages": ",".join(map(str, t.pages)),
            })
        self._fill(self.tbl, ids, docs, metas)

    def _query(self, col, query: str, k: int) -> dict:
        return col.query(query_embeddings=self.embedder.embed([query]), n_results=min(k, col.count()))

    def search_sap(self, query: str, k: int = 6) -> list[TextChunk]:
        if self.sap is None:
            return []
        res = self._query(self.sap, query, k)
        hits = [TextChunk(m["source"], m["page"], d) for d, m in zip(res["documents"][0], res["metadatas"][0])]
        return sorted(hits, key=lambda c: c.page)

    def search_tables(self, query: str, k: int = 2) -> list[TableOutput]:
        if self.tbl is None:
            return []
        return [self._tables[i] for i in self._query(self.tbl, query, k)["ids"][0] if i in self._tables]

    def describe(self) -> list[tuple[str, int]]:
        return [(c.name, c.count()) for c in (self.sap, self.tbl) if c is not None]
