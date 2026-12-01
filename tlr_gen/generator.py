"""Fill a report template from SAP chunks and table outputs, producing format-neutral blocks."""
from __future__ import annotations

import fnmatch
import re
from collections import defaultdict
from dataclasses import dataclass, field

import yaml

from .llm import LLM
from .pdf_reader import TableOutput, TextChunk

MISSING = "[Not available in the provided source documents]"
MAX_TABLE_CHARS = 8000
MAX_CONTEXT_TABLE_CHARS = 24000
SAP_TOP_K = 6
TABLE_TOP_K = 2
TITLE_SMALL_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "nor", "of", "on", "or", "per", "the", "to", "vs", "via", "with",
}
TITLE_ACRONYMS = {
    "ADC", "AE", "AESI", "ALK", "ATA", "BRAF", "CD30", "CD8", "CPS", "CR", "CSR", "CT", "CTCAE", "DOR", "ECOG", "EGFR", "EORTC",
    "EQ-5D-5L", "FAS", "HNSCC", "IDOR", "IPFS", "IRECIST", "MDSC", "MMAE", "MRI", "NCI", "NSCLC", "ORR", "OS", "PD", "PD-1", "PD-L1",
    "PFS", "PK", "PR", "QLQ", "RECIST", "ROS1", "SAE", "SAP", "SD", "TEAE", "TLF", "TLFS", "TPS", "VAS", "WHO",
}

SYSTEM = (
    "You are a regulatory medical writer drafting a Clinical Study Report from a Statistical "
    "Analysis Plan (SAP) and clinical table outputs. Use ONLY the supplied source excerpts. "
    "Never invent or round numbers; copy statistics exactly as shown. Cite the supporting "
    "table in parentheses, e.g. (Table 14.2.1). If required information is absent, write "
    f"'{MISSING}'. Write formal past-tense prose in plain paragraphs separated by blank lines, "
    "with no markdown, headings or bullet symbols."
)


@dataclass
class Block:
    kind: str  # title | h1 | p | caption | table | pre | pagebreak
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)


def load_template(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def retrieve_sap(chunks: list[TextChunk], keywords: list[str], top_k: int = 6) -> list[TextChunk]:
    kws = [k.lower() for k in keywords]
    scored = [(sum(c.text.lower().count(k) for k in kws), i) for i, c in enumerate(chunks)]
    best = sorted((s for s in scored if s[0] > 0), reverse=True)[:top_k]
    return [chunks[i] for _, i in sorted(best, key=lambda s: s[1])]


def select_tables(tables: list[TableOutput], patterns: list[str], keywords: list[str]) -> list[TableOutput]:
    kws = [k.lower() for k in keywords]
    return [
        t
        for t in tables
        if any(fnmatch.fnmatch(t.number, p) for p in patterns) or any(k in t.title.lower() for k in kws)
    ]


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _fmt(template: str, values: dict) -> str:
    return template.format_map(defaultdict(lambda: "[TBD]", values))


def _normalize_ws(text: str) -> str:
    s = re.sub(r"\s+", " ", text).strip()
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"([(/-])\s+", r"\1", s)
    s = re.sub(r"\s+([)/-])", r"\1", s)
    return s


def _title_word(word: str, is_first: bool, is_after_colon: bool) -> str:
    m = re.match(r"^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9]*)$", word)
    if not m:
        return word
    lead, core, trail = m.groups()
    if not core:
        return word
    upper = core.upper()
    if upper in TITLE_ACRONYMS or any(ch.isdigit() for ch in core):
        out = upper
    elif core.lower() in TITLE_SMALL_WORDS and not is_first and not is_after_colon:
        out = core.lower()
    else:
        out = core[0].upper() + core[1:].lower()
    return f"{lead}{out}{trail}"


def _polish_study_title(text: str) -> str:
    s = _normalize_ws(text).strip(" .")
    if not s or s in {"[TBD]", MISSING}:
        return s
    words = s.split(" ")
    out: list[str] = []
    for i, w in enumerate(words):
        prev = out[-1] if out else ""
        out.append(_title_word(w, is_first=(i == 0), is_after_colon=prev.endswith(":")))
    return " ".join(out)


def extract_fields(llm: LLM, fields: dict, sap: list[TextChunk], tables: list[TableOutput]) -> dict:
    context = "\n\n".join(c.text for c in sap[:3]) + "\n\n" + "\n".join(f"{t.kind} {t.number} {t.title}" for t in tables[:10])
    spec = "\n".join(f"- {k}: {v}" for k, v in fields.items())
    user = f"Return a JSON object with these keys (null if not found):\n{spec}\n\nSOURCE:\n{context}"
    data = llm.complete_json(SYSTEM, user)
    values = {}
    for k in fields:
        value = str(data.get(k) or "[TBD]").strip()
        if k == "study_title":
            value = _polish_study_title(value)
        else:
            value = _normalize_ws(value)
        values[k] = value
    return values


def build_report(template: dict, sap: list[TextChunk], tables: list[TableOutput], llm: LLM, store=None):
    warnings: list[str] = []
    values = extract_fields(llm, template.get("fields", {}), sap, tables)

    blocks = [Block("title", _fmt(template["title"], values))]
    blocks += [Block("p", _fmt(line, values)) for line in template.get("title_page", [])]
    blocks.append(Block("pagebreak"))

    for sec in template["sections"]:
        keywords = sec.get("sap_keywords", [])
        tbl_hits = select_tables(tables, sec.get("tables", []), sec.get("table_keywords", []))
        context_tables = list(tbl_hits)

        if store:
            query = f"{sec['title']}. {' '.join(sec['instruction'].split())} {' '.join(keywords)}"
            sap_hits = store.search_sap(query, SAP_TOP_K)
            if sec.get("tables") or sec.get("table_keywords"):
                # Semantic extras inform the narrative but are not embedded in the report.
                context_tables += [t for t in store.search_tables(query, TABLE_TOP_K) if t not in tbl_hits]
        else:
            sap_hits = retrieve_sap(sap, keywords + sec["title"].split(), SAP_TOP_K)

        sap_ctx = "\n\n".join(f"[SAP p.{c.page}]\n{c.text}" for c in sap_hits) or "(none)"
        tbl_parts, used = [], 0
        for t in context_tables:
            body = t.text[:MAX_TABLE_CHARS]
            if used + len(body) > MAX_CONTEXT_TABLE_CHARS:
                break
            used += len(body)
            tbl_parts.append(f"[{t.kind} {t.number}: {t.title}]\n{body}")
        tbl_ctx = "\n\n".join(tbl_parts) or "(none)"

        user = (
            f"Section: {sec['title']}\nInstruction: {' '.join(sec['instruction'].split())}\n\n"
            f"SAP EXCERPTS:\n{sap_ctx}\n\nTABLE OUTPUTS:\n{tbl_ctx}"
        )
        narrative = llm.complete(SYSTEM, user)

        unsupported = {n for n in _numbers(narrative) - _numbers(sap_ctx + tbl_ctx) if len(n) > 1 or "." in n}
        if unsupported:
            warnings.append(f"{sec['title']}: numbers not found in sources: {sorted(unsupported)}")

        blocks.append(Block("h1", sec["title"]))
        blocks += [Block("p", p.strip()) for p in re.split(r"\n\s*\n", narrative) if p.strip()]

        if sec.get("embed_tables"):
            for t in tbl_hits:
                blocks.append(Block("caption", f"{t.kind} {t.number}: {t.title}"))
                blocks.append(Block("table", rows=t.rows) if t.rows else Block("pre", t.text))
    return blocks, warnings
