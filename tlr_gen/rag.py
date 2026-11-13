"""ChromaDB index and semantic retrieval for SAP chunks and table outputs.

Naming:
  collections  csr-<study-slug>-<content-hash>-<sap|tbl>-<oai|loc>
  SAP chunks   sap:<source-slug>:p<page>:c<n>          e.g. sap:zvt-301-sap:p003:c01
  tables       tbl:<number>:<source-slug>:p<page>      e.g. tbl:14.2.1:zvt-301-tables:p003
The hash makes re-indexing idempotent, and the backend suffix keeps embedding spaces separate.
Every collection and item carries a study_id; searches filter on it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import chromadb

from .pdf_reader import TableOutput, TextChunk

OPENAI_EMBED_MODEL = "text-embedding-3-small"
MAX_EMBED_CHARS = 6000
BATCH = 64
TAGS = {"openai": "oai", "local": "loc"}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:20].strip("-") or "doc"


def _study_slug(study_id: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", study_id.lower()).strip("-")[:40].strip("-") or "study"


def _digest(parts: Iterable[str]) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p.encode("utf-8"))
    return h.hexdigest()[:8]


def _backend(choice: str) -> str:
    has_remote = bool(os.getenv("OPENAI_API_KEY") or os.getenv("AZURE_OPENAI_ENDPOINT"))
    return "openai" if choice == "openai" or (choice == "auto" and has_remote) else "local"


def _stored(client, tag: str, study_id: str | None = None) -> list:
    """Collections made by this tool for one embedding backend, newest first."""
    cols = [
        c for c in client.list_collections()
        if (c.metadata or {}).get("study_id") and c.name.endswith(f"-{tag}") and (study_id is None or c.metadata["study_id"] == study_id)
    ]
    return sorted(cols, key=lambda c: c.metadata.get("indexed_at", ""), reverse=True)


def list_studies(persist_dir: str | Path, backend: str = "auto") -> dict[str, str]:
    """Indexed studies for the embedding backend -> short description of the newest SAP/tables."""
    if not Path(persist_dir).exists():
        return {}
    client = chromadb.PersistentClient(path=str(persist_dir))
    studies: dict[str, dict[str, object]] = {}
    for c in _stored(client, TAGS[_backend(backend)]):
        studies.setdefault(c.metadata["study_id"], {}).setdefault(c.metadata.get("kind"), c)
    out = {}
    for sid, kinds in sorted(studies.items()):
        parts = [f"{k.upper()}: {c.metadata.get('source', '?')}" for k, c in kinds.items() if k]
        latest = max(c.metadata.get("indexed_at", "") for c in kinds.values())[:10]
        out[sid] = f"{sid}  ({'; '.join(parts)}; indexed {latest})"
    return out


class Embedder:
    """OpenAI/Azure embeddings when credentials exist, else Chroma's local ONNX MiniLM model."""

    def __init__(self, backend: str = "auto"):
        self.backend = _backend(backend)
        self.tag = TAGS[self.backend]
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
    def __init__(self, persist_dir: str | Path, embedder: Embedder, study_id: str):
        self.client = chromadb.PersistentClient(path=str(persist_dir))
        self.embedder = embedder
        self.study_id = study_id
        self.sap = None
        self.tbl = None
        self._tables: dict[str, TableOutput] = {}

    def _collection(self, name: str, kind: str, source: str):
        meta = {
            "hnsw:space": "cosine", "study_id": self.study_id, "kind": kind, "source": source,
            "indexed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        return self.client.get_or_create_collection(name, metadata=meta, embedding_function=None)

    def _fill(self, col, ids, docs, metas) -> None:
        if col.count() != len(ids):
            col.upsert(ids=ids, documents=docs, metadatas=metas, embeddings=self.embedder.embed(docs))

    def index_sap(self, chunks: list[TextChunk]) -> None:
        if not chunks:
            return
        name = f"csr-{_study_slug(self.study_id)}-{_digest(c.text for c in chunks)}-sap-{self.embedder.tag}"
        self.sap = self._collection(name, "sap", chunks[0].source)
        ids, docs, metas, seen = [], [], [], {}
        for c in chunks:
            n = seen[c.page] = seen.get(c.page, 0) + 1
            ids.append(f"sap:{_slug(c.source)}:p{c.page:03d}:c{n:02d}")
            docs.append(c.text)
            metas.append({"type": "sap", "study_id": self.study_id, "source": c.source, "page": c.page})
        self._fill(self.sap, ids, docs, metas)

    def index_tables(self, tables: list[TableOutput]) -> None:
        if not tables:
            return
        name = f"csr-{_study_slug(self.study_id)}-{_digest(t.text for t in tables)}-tbl-{self.embedder.tag}"
        self.tbl = self._collection(name, "tbl", tables[0].source)
        ids, docs, metas = [], [], []
        for t in tables:
            tid = f"tbl:{t.number}:{_slug(t.source)}:p{t.pages[0]:03d}"
            self._tables[tid] = t
            ids.append(tid)
            docs.append(f"{t.kind} {t.number}: {t.title}\n{t.text[:MAX_EMBED_CHARS]}")
            # text and rows are stored whole so load_study() can rebuild the output without the PDF.
            metas.append({
                "type": t.kind.lower(), "study_id": self.study_id, "number": t.number, "title": t.title,
                "source": t.source, "pages": ",".join(map(str, t.pages)),
                "text": t.text, "rows_json": json.dumps(t.rows),
            })
        self._fill(self.tbl, ids, docs, metas)

    def load_study(self) -> tuple[list[TextChunk], list[TableOutput]]:
        """Attach to the newest stored SAP/table collections of this study and return their contents."""
        found = {c.metadata.get("kind"): c for c in reversed(_stored(self.client, self.embedder.tag, self.study_id))}
        if "sap" not in found:
            raise LookupError(f"No indexed SAP found for study '{self.study_id}'.")
        self.sap, self.tbl = found["sap"], found.get("tbl")

        got = self.sap.get(where={"study_id": self.study_id}, include=["documents", "metadatas"])
        chunks = [TextChunk(m["source"], m["page"], d) for _, d, m in sorted(zip(got["ids"], got["documents"], got["metadatas"]))]

        tables: list[TableOutput] = []
        if self.tbl is not None:
            got = self.tbl.get(where={"study_id": self.study_id}, include=["metadatas"])
            for tid, m in zip(got["ids"], got["metadatas"]):
                t = TableOutput(
                    m["number"], m["type"].title(), m["title"], m["source"],
                    [int(p) for p in m["pages"].split(",")], m["text"], json.loads(m["rows_json"]),
                )
                self._tables[tid] = t
                tables.append(t)
            tables.sort(key=lambda t: (t.source, t.pages[0]))
        return chunks, tables

    def _query(self, col, query: str, k: int) -> dict:
        return col.query(
            query_embeddings=self.embedder.embed([query]), n_results=min(k, col.count()),
            where={"study_id": self.study_id},
        )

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
