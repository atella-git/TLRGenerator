"""Generate a clinical study report from a SAP PDF and clinical table PDFs.

Usage (from the project folder, with GenAI gateway settings in .env):
    python -m tlr_gen.cli --sap sap.pdf --tables tables.pdf --out report.rtf
    python -m tlr_gen.cli --sap sap.pdf --tables t1.pdf t2.pdf --out report.pdf --dry-run
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from .generator import build_report, load_template
from .llm import LLM
from .pdf_reader import StudyMismatch, read_sap, read_tables, resolve_study
from .rag import Embedder, RagStore
from .writers import write_docx, write_pdf, write_rtf

WRITERS = {".rtf": write_rtf, ".pdf": write_pdf, ".docx": write_docx}
load_dotenv(Path(__file__).parent.parent / ".env")

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sap", required=True, help="Statistical Analysis Plan PDF")
    ap.add_argument("--tables", required=True, nargs="+", help="Clinical table output PDF(s)")
    ap.add_argument("--template", default=str(Path(__file__).parent.parent / "template.yaml"))
    ap.add_argument("--out", required=True, help="Output file; .rtf, .docx or .pdf decides the format")
    ap.add_argument("--model", help="GenAI model ID override (defaults to GENAI_MODEL)")
    ap.add_argument("--dry-run", action="store_true", help="Skip LLM calls; test parsing and layout only")
    ap.add_argument("--no-rag", action="store_true", help="Use keyword retrieval instead of ChromaDB")
    ap.add_argument("--embedding", choices=["auto", "openai", "local"], default="auto")
    ap.add_argument("--study-id", default="", help="Study/protocol ID; default is detected from the SAP")
    ap.add_argument("--chroma-dir", default=str(Path(__file__).parent.parent / ".chroma"))
    args = ap.parse_args()

    ext = Path(args.out).suffix.lower()
    if ext not in WRITERS:
        ap.error("--out must end with .rtf, .docx or .pdf")

    try:
        llm = LLM(args.model, args.dry_run)
    except ValueError as exc:
        ap.error(str(exc))

    sap = read_sap(args.sap)
    tables = [t for f in args.tables for t in read_tables(f)]
    try:
        study, study_warnings = resolve_study(args.study_id, sap, tables)
    except StudyMismatch as exc:
        ap.error(str(exc))
    print(f"Study: {study} | SAP chunks: {len(sap)} | table outputs: {len(tables)}")
    for t in tables:
        print(f"  {t.kind} {t.number}: {t.title} (pages {t.pages})")

    store = None
    if not args.no_rag:
        store = RagStore(args.chroma_dir, Embedder(args.embedding), study)
        store.index_sap(sap)
        store.index_tables(tables)
        for name, count in store.describe():
            print(f"Chroma collection {name}: {count} items")

    blocks, warnings = build_report(load_template(args.template), sap, tables, llm, store)
    WRITERS[ext](blocks, args.out)

    for w in study_warnings + warnings:
        print(f"WARNING - verify: {w}", file=sys.stderr)
    print(f"Report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
