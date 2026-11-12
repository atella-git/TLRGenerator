"""AI review assistant: applies user feedback to the report as targeted block edits."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace

from .generator import MISSING, Block, _numbers
from .llm import LLM

TEXT_KINDS = {"title", "h1", "p", "caption"}

SYSTEM = (
    "You are an editing assistant for a draft Clinical Study Report. The user gives feedback; "
    "respond with edits to the report. Use ONLY the report text and the supplied source excerpts. "
    "Never invent or round numbers; copy statistics exactly as shown and keep table citations "
    f"such as (Table 14.2.1). If information is absent, write '{MISSING}'. Write formal "
    "past-tense prose with no markdown. Tables cannot be edited.\n"
    "Reply with ONLY a JSON object:\n"
    '{"summary": "<one or two sentences on what changed, or the answer if the user asked a question>", '
    '"edits": [{"op": "replace" | "insert_after" | "delete", "index": <int>, "text": "<new text>"}]}\n'
    "Indices are the bracketed numbers in the report listing. 'replace' rewrites one whole block, "
    "'insert_after' adds a new paragraph after the block, 'delete' removes a paragraph (no text). "
    "Return an empty edits list when no change is needed."
)


def revise(llm: LLM, blocks: list[Block], feedback: str, sources: str) -> tuple[list[Block], str, list[str]]:
    listing = "\n\n".join(f"[{i}] ({b.kind}) {b.text}" for i, b in enumerate(blocks) if b.kind in TEXT_KINDS)
    user = f"REPORT:\n{listing}\n\nSOURCE EXCERPTS:\n{sources or '(none)'}\n\nUSER FEEDBACK:\n{feedback}"
    data = llm.complete_json(SYSTEM, user)
    summary = str(data.get("summary") or "").strip()
    if not data:
        return blocks, "I could not produce a valid edit for that request. Please rephrase it.", []

    replaced: dict[int, str] = {}
    deleted: set[int] = set()
    inserted: dict[int, list[str]] = defaultdict(list)
    for e in data.get("edits") or []:
        try:
            i, op, text = int(e["index"]), e.get("op"), str(e.get("text") or "").strip()
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if not 0 <= i < len(blocks) or blocks[i].kind not in TEXT_KINDS:
            continue
        if op == "replace" and text:
            replaced[i] = text
        elif op == "delete" and blocks[i].kind == "p":
            deleted.add(i)
        elif op == "insert_after" and text:
            inserted[i] += [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    out: list[Block] = []
    for i, b in enumerate(blocks):
        if i not in deleted:
            out.append(replace(b, text=replaced[i]) if i in replaced else b)
        out += [Block("p", p) for p in inserted.get(i, [])]

    changed = list(replaced.values()) + [p for ps in inserted.values() for p in ps]
    known = _numbers(sources + " ".join(b.text for b in blocks) + " " + feedback)
    unsupported = {n for n in _numbers(" ".join(changed)) - known if len(n) > 1 or "." in n}
    warnings = [f"Assistant edit: numbers not found in sources: {sorted(unsupported)}"] if unsupported else []

    n_edits = len(replaced) + len(deleted) + sum(map(len, inserted.values()))
    if not summary:
        summary = f"Applied {n_edits} edit(s)." if n_edits else "No changes were made."
    return out, summary, warnings
