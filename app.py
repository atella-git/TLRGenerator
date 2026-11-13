"""Streamlit UI for the CSR generator.  Run: streamlit run app.py"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from tlr_gen.assistant import revise
from tlr_gen.generator import build_report, load_template
from tlr_gen.llm import LLM
from tlr_gen.pdf_reader import read_sap, read_tables, resolve_study
from tlr_gen.rag import Embedder, RagStore, list_studies
from tlr_gen.writers import write_docx, write_pdf, write_rtf

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
SAMPLE_SAP = ROOT / "samples" / "sample_sap.pdf"
SAMPLE_TABLES = ROOT / "samples" / "sample_tables.pdf"
CHROMA_DIR = ROOT / ".chroma"
MIME = {
    "rtf": "application/rtf",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
WRITERS = {"rtf": write_rtf, "pdf": write_pdf, "docx": write_docx}

st.set_page_config(page_title="TLR Report Generator", layout="wide")
st.title("TLR Report Generator")
st.caption("SAP + clinical table PDFs + template -> RTF or PDF report")

with st.sidebar:
    st.header("Settings")
    fmt = st.radio("Output format", ["docx", "rtf", "pdf"], horizontal=True)
    dry_run = st.checkbox("Dry run (no LLM calls)", help="Tests parsing and layout without an API key.")
    api_key = st.text_input("Anthropic API key", type="password", disabled=dry_run, help="Or set ANTHROPIC_API_KEY.")
    model = st.text_input("Model", placeholder="claude-sonnet-4-5", disabled=dry_run)
    use_rag = st.checkbox("Use RAG (ChromaDB)", value=True, help="Semantic retrieval of SAP chunks and tables.")
    embedding = st.radio(
        "Embeddings", ["auto", "openai", "local"], horizontal=True, disabled=not use_rag,
        help="auto = OpenAI/Azure if OpenAI credentials exist, else a local model (Anthropic has no embeddings).",
    )
    template_file = st.file_uploader("Custom template (YAML)", type=["yaml", "yml"])

    st.header("Inputs")
    stored: dict[str, str] = {}
    if use_rag:
        try:
            stored = list_studies(CHROMA_DIR / embedding, embedding)
        except Exception as exc:
            st.warning(f"Could not read the ChromaDB index: {exc}")
    reuse = st.selectbox(
        "Reuse indexed study", list(stored), index=None, format_func=stored.get,
        placeholder="None - use the files below", disabled=not stored,
        help="Generate from a study already stored in ChromaDB (newest SAP and tables), without uploading PDFs.",
    )
    study_in = st.text_input(
        "Study ID", placeholder="Auto-detected from the SAP", disabled=bool(reuse),
        help="Scopes retrieval to this study and is checked against the SAP and table PDFs.",
    )
    SAMPLES_OK = SAMPLE_SAP.exists() and SAMPLE_TABLES.exists()
    use_samples = st.checkbox("Use sample input files", value=SAMPLES_OK, disabled=bool(reuse))
    sap_up = st.file_uploader("Statistical Analysis Plan (PDF)", type="pdf", disabled=use_samples or bool(reuse))
    tables_up = st.file_uploader(
        "Clinical table outputs (PDF)", type="pdf", accept_multiple_files=True, disabled=use_samples or bool(reuse)
    )
    if use_samples and not SAMPLES_OK and not reuse:
        st.warning("Sample files not found. Run `python make_samples.py` first.")


def _save(upload, folder: Path) -> Path:
    p = folder / upload.name
    p.write_bytes(upload.getvalue())
    return p


def _unique(cols: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for c in cols:
        seen[c] = seen.get(c, 0) + 1
        out.append(c if seen[c] == 1 else f"{c} ({seen[c]})")
    return out


def _set_key() -> None:
    if api_key and not dry_run:
        os.environ["ANTHROPIC_API_KEY"] = api_key


def render(blocks, fmt: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"csr_report.{fmt}"
        WRITERS[fmt](blocks, str(out))
        return out.read_bytes()


def generate() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if template_file:
            tpl_path = tmp_dir / "template.yaml"
            tpl_path.write_bytes(template_file.getvalue())
        else:
            tpl_path = ROOT / "template.yaml"

        _set_key()

        study_warnings: list[str] = []
        if reuse:
            study = reuse
            store = RagStore(CHROMA_DIR / embedding, Embedder(embedding), study)
            sap, tables = store.load_study()
        else:
            if use_samples:
                sap_path, table_paths = SAMPLE_SAP, [SAMPLE_TABLES]
            else:
                sap_path, table_paths = _save(sap_up, tmp_dir), [_save(t, tmp_dir) for t in tables_up]
            sap = read_sap(sap_path)
            tables = [t for p in table_paths for t in read_tables(p)]
            study, study_warnings = resolve_study(study_in, sap, tables)
            store = None
            if use_rag:
                # Separate index per embedding type; vector dimensions differ between models.
                store = RagStore(CHROMA_DIR / embedding, Embedder(embedding), study)
                store.index_sap(sap)
                store.index_tables(tables)
        blocks, warnings = build_report(load_template(str(tpl_path)), sap, tables, LLM(model or None, dry_run), store)

        # Source excerpts the assistant may draw on when revising.
        sources = "\n\n".join(f"[{t.kind} {t.number}: {t.title}]\n{t.text[:6000]}" for t in tables)[:30000]
        sources += "\n\n" + "\n\n".join(f"[SAP p.{c.page}]\n{c.text}" for c in sap)[:20000]
        return {
            "fmt": fmt,
            "blocks": blocks,
            "history": [],
            "chat": [],
            "sources": sources,
            "study": study,
            "warnings": study_warnings + warnings,
            "tables": [(t.kind, t.number, t.title, ", ".join(map(str, t.pages))) for t in tables],
            "sap_chunks": len(sap),
            "index": store.describe() if store else [],
        }


ready = bool(reuse or (use_samples and SAMPLES_OK) or (not use_samples and sap_up and tables_up))
if st.sidebar.button("Generate report", type="primary", disabled=not ready, use_container_width=True):
    try:
        with st.spinner("Reading PDFs and drafting sections..."):
            st.session_state["result"] = generate()
    except Exception as exc:
        st.session_state.pop("result", None)
        st.error(f"Generation failed: {exc}")

res = st.session_state.get("result")
if not res:
    st.info("Choose inputs in the left panel and click Generate report.")
if res:
    with st.sidebar:
        st.divider()
        st.success(f"Report ready for study {res['study']} ({res['sap_chunks']} SAP chunks, {len(res['tables'])} table outputs).")
        st.download_button(
            f"Download csr_report.{res['fmt']}", render(res["blocks"], res["fmt"]), f"csr_report.{res['fmt']}", MIME[res["fmt"]],
            use_container_width=True,
        )
        assistant_on = st.toggle("AI assistant", help="Floating chat that revises the report from your feedback.")

        for w in res["warnings"]:
            st.warning(f"Verify: {w}")

        if res["index"]:
            with st.expander("ChromaDB index"):
                st.dataframe(pd.DataFrame(res["index"], columns=["Collection", "Items"]), hide_index=True)

        with st.expander("Detected table outputs"):
            st.dataframe(pd.DataFrame(res["tables"], columns=["Type", "Number", "Title", "Pages"]), hide_index=True)

    if assistant_on:
        theme = getattr(st.context, "theme", None)
        dark = getattr(theme, "type", None) == "dark"
        st.markdown(
            f"""<style>
            .st-key-assistant_panel {{
                position: fixed; right: 1.5rem; bottom: 1.5rem; width: 420px; max-width: 92vw;
                z-index: 1000; padding: 1rem; border-radius: 12px;
                border: 1px solid rgba(128,128,128,.4); box-shadow: 0 8px 28px rgba(0,0,0,.35);
                background: {'#1e1e1e' if dark else '#ffffff'};
            }}
            </style>""",
            unsafe_allow_html=True,
        )
        with st.container(key="assistant_panel"):
            st.markdown("**AI assistant**")
            with st.container(height=320, border=True):
                if not res["chat"]:
                    st.caption("Type feedback below, e.g. \"Shorten the safety summary\".")
                for m in res["chat"]:
                    with st.chat_message(m["role"]):
                        st.write(m["content"])
            if st.button("Undo last change", disabled=not res["history"]):
                res["blocks"] = res["history"].pop()
                res["chat"].append({"role": "assistant", "content": "Reverted the last change."})
                st.rerun()
            feedback = st.chat_input("Your feedback on the report", disabled=dry_run)
            if feedback:
                res["chat"].append({"role": "user", "content": feedback})
                try:
                    with st.spinner("Revising the report..."):
                        _set_key()
                        new_blocks, summary, new_warnings = revise(LLM(model or None, dry_run), res["blocks"], feedback, res["sources"])
                    if new_blocks != res["blocks"]:
                        res["history"].append(res["blocks"])
                        res["blocks"] = new_blocks
                    res["warnings"] += new_warnings
                    res["chat"].append({"role": "assistant", "content": summary})
                except Exception as exc:
                    res["chat"].append({"role": "assistant", "content": f"Revision failed: {exc}"})
                st.rerun()

    with st.container():
        st.subheader("Report review")
        with st.container(border=True):
            for b in res["blocks"]:
                if b.kind == "title":
                    st.title(b.text)
                elif b.kind == "h1":
                    st.subheader(b.text)
                elif b.kind == "p":
                    st.write(b.text)
                elif b.kind == "caption":
                    st.markdown(f"**{b.text}**")
                elif b.kind == "table" and b.rows:
                    width = max(len(r) for r in b.rows)
                    rows = [r + [""] * (width - len(r)) for r in b.rows]
                    st.dataframe(pd.DataFrame(rows[1:], columns=_unique(rows[0])), hide_index=True)
                elif b.kind == "pre":
                    st.code(b.text, language=None)
