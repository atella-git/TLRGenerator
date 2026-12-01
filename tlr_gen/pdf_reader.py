"""Extract text chunks from a SAP PDF and individual outputs from a clinical table PDF."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

TITLE_RE = re.compile(r"^\s*(Table|Listing|Figure)\s+(\d+(?:\.\d+)*)\b[:.\s-]*(.*)$", re.I)
HEADING_RE = re.compile(r"^\s*\d+(\.\d+)*\.?\s+[A-Z]")
# Requires a digit in the ID so "Study: Placebo" is not mistaken for one.
STUDY_RE = re.compile(r"\b(?:Protocol|Study)\s*(?:Number|No\.?|ID|Identifier)?\s*[:#]\s*((?=[\w./-]*\d)[A-Za-z0-9][\w./-]{1,30})", re.I)


@dataclass
class TextChunk:
    source: str
    page: int
    text: str


@dataclass
class TableOutput:
    number: str
    kind: str
    title: str
    source: str
    pages: list[int] = field(default_factory=list)
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)


class StudyMismatch(ValueError):
    """The SAP, the tables and/or the entered study ID refer to different studies."""


def find_study_ids(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(1).rstrip(".,;/-") for m in STUDY_RE.finditer(text)))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def resolve_study(entered: str, sap: list[TextChunk], tables: list[TableOutput]) -> tuple[str, list[str]]:
    """Pick the study ID (entered, else detected in the SAP) and verify the tables belong to it.

    Raises StudyMismatch on a definite conflict; other doubts come back as warnings."""
    warnings: list[str] = []
    sap_ids = find_study_ids("\n".join(c.text for c in sap[:8]))
    entered = entered.strip()
    study = entered or (sap_ids[0] if sap_ids else "")
    if not study:
        study = Path(sap[0].source).stem if sap else "unknown"
        warnings.append(f"No study ID found in the SAP; using '{study}'. Enter a Study ID to be sure retrieval is scoped correctly.")
    elif entered and sap_ids and _norm(entered) not in map(_norm, sap_ids):
        raise StudyMismatch(f"Study ID '{entered}' does not match the SAP, which says {', '.join(sap_ids)}.")

    table_text = "\n".join(t.text for t in tables)
    table_ids = find_study_ids(table_text)
    if table_ids and _norm(study) not in map(_norm, table_ids):
        raise StudyMismatch(f"Study '{study}' (SAP) does not match the table outputs, which say {', '.join(table_ids)}.")
    if not table_ids and _norm(study) not in _norm(table_text):
        warnings.append(f"Could not confirm that the table outputs belong to study '{study}'.")
    return study, warnings


def read_sap(path: str | Path, max_chars: int = 1500) -> list[TextChunk]:
    """Split the SAP into page-tagged chunks, starting a new chunk at numbered headings."""
    chunks: list[TextChunk] = []
    name = Path(path).name
    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            buf: list[str] = []
            size = 0
            for line in (page.extract_text() or "").splitlines():
                if not line.strip():
                    continue
                starts_section = HEADING_RE.match(line) and size > 300
                if buf and (size + len(line) > max_chars or starts_section):
                    chunks.append(TextChunk(name, page_no, "\n".join(buf)))
                    buf, size = [], 0
                buf.append(line)
                size += len(line) + 1
            if buf:
                chunks.append(TextChunk(name, page_no, "\n".join(buf)))
    return chunks


def read_tables(path: str | Path) -> list[TableOutput]:
    """Split a table PDF into outputs (one per 'Table x.y.z' title, merging continued pages)."""
    outputs: list[TableOutput] = []
    current: TableOutput | None = None
    stem = Path(path).stem

    def merge_stacked_headers(rows: list[list[str]]) -> list[list[str]]:
        if len(rows) < 2:
            return rows
        depth = 0
        for row in rows:
            lead = row[0].strip() if row else ""
            if lead:
                break
            depth += 1
        if depth < 2:
            return rows

        width = max(len(r) for r in rows)
        merged: list[str] = []
        for col in range(width):
            parts = []
            for row in rows[:depth]:
                cell = row[col].strip() if col < len(row) else ""
                if cell:
                    parts.append(cell)
            joined = " ".join(parts)
            joined = re.sub(r"\s+(\(N\s*=\s*[^)]+\))\s*$", r"\n\1", joined, flags=re.I)
            merged.append(joined)
        return [merged] + rows[depth:]

    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            lines = [ln for ln in text.splitlines() if ln.strip()]
            head_idx = next((i for i, ln in enumerate(lines[:8]) if TITLE_RE.match(ln)), None)
            head = TITLE_RE.match(lines[head_idx]) if head_idx is not None else None
            continued = "continued" in " ".join(lines[:8]).lower()
            rows = [
                [(c or "").replace("\n", " ").strip() for c in row]
                for tbl in page.extract_tables()
                for row in tbl
                if any(c and c.strip() for c in row)
            ]
            rows = merge_stacked_headers(rows)

            if head and not (continued and current and current.number == head.group(2)):
                title = head.group(3).strip()
                if not title and head_idx + 1 < len(lines):
                    title = lines[head_idx + 1].strip()
                current = TableOutput(
                    number=head.group(2), kind=head.group(1).title(), title=title, source=Path(path).name
                )
                outputs.append(current)
            elif current is None:
                current = TableOutput(number=f"{stem}-p{page_no}", kind="Table", title=stem, source=Path(path).name)
                outputs.append(current)

            if current.rows and rows and rows[0] == current.rows[0]:
                rows = rows[1:]  # repeated header on continuation page
            current.pages.append(page_no)
            current.text += ("\n" if current.text else "") + text
            current.rows.extend(rows)
    return outputs
