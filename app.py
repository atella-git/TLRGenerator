"""Streamlit UI for the CSR generator.  Run: streamlit run app.py"""
from __future__ import annotations

import tempfile
from pathlib import Path
from html import escape

import truststore

truststore.inject_into_ssl()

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
LOGO_PATH = ROOT / "resources" / "pfe.png"
BOOTSTRAP_THEMES = {
    "Flatly": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/flatly/bootstrap.min.css",
    "Cerulean": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/cerulean/bootstrap.min.css",
    "Cosmo": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/cosmo/bootstrap.min.css",
    "Darkly": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/darkly/bootstrap.min.css",
    "Lumen": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/lumen/bootstrap.min.css",
}
MIME = {
    "rtf": "application/rtf",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
WRITERS = {"rtf": write_rtf, "pdf": write_pdf, "docx": write_docx}

st.set_page_config(page_title="Top Line Report Generator", layout="wide")
if "bootstrap_theme" not in st.session_state:
    st.session_state["bootstrap_theme"] = "Flatly"
active_theme = st.session_state.get("bootstrap_theme", "Flatly")
theme_css = BOOTSTRAP_THEMES.get(active_theme, BOOTSTRAP_THEMES["Flatly"])
st.markdown(
    f"""<link rel="stylesheet" href="{theme_css}">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.7.2/css/all.min.css">
    <style>
    [data-testid="stDeployButton"] {{
        display: none !important;
    }}
    .tlr-app-title {{
        margin-top: .2rem;
        margin-bottom: .15rem;
        font-weight: 700;
        color: #0093d0;
    }}
    .tlr-app-subtitle {{
        color: #5f6b7a;
        margin-bottom: .8rem;
    }}
    .st-key-action_controls button[kind="primary"] p::before {{
        font-family: "Font Awesome 6 Free";
        font-weight: 900;
        content: "\\f044\\00a0";
    }}
    .st-key-action_controls button[kind="secondary"] p::before {{
        font-family: "Font Awesome 6 Free";
        font-weight: 900;
        content: "\\f1c2\\00a0";
    }}
    .st-key-nav_main button p::before {{
        font-family: "Font Awesome 6 Free";
        font-weight: 900;
        content: "\\f015\\00a0";
        color: #0093d0;
    }}
    .st-key-nav_help button p::before {{
        font-family: "Font Awesome 6 Free";
        font-weight: 900;
        content: "\\f059\\00a0";
        color: #0093d0;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)
logo_col, title_col = st.columns([1, 12])
with logo_col:
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=126)
with title_col:
    st.markdown(
        "<h1 class='tlr-app-title'><i class='fa-solid fa-chart-line'></i> Top Line Report Generator</h1>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div class='tlr-app-subtitle'><i class='bi bi-file-earmark-medical'></i> SAP + clinical table PDFs + template to produce regulatory-ready draft output.</div>",
        unsafe_allow_html=True,
    )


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


def render(blocks, fmt: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"csr_report.{fmt}"
        WRITERS[fmt](blocks, str(out))
        return out.read_bytes()


def _render_table_html(rows: list[list[str]]) -> str:
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows]
    headers = [escape(c).replace("\n", "<br/>") for c in _unique(padded[0])]
    body = [
        [escape(c).replace("\n", "<br/>") for c in row]
        for row in padded[1:]
    ]
    parts = [
        "<style>",
        ".tlr-table-wrap{overflow-x:auto;}",
        ".tlr-table{border-collapse:collapse; width:100%; font-size:0.9rem;}",
        ".tlr-table th,.tlr-table td{border:1px solid #d9d9d9; padding:6px 8px; vertical-align:top;}",
        ".tlr-table th{text-align:center; white-space:pre-line;}",
        ".tlr-table td{white-space:pre-line;}",
        "</style>",
        "<div class='tlr-table-wrap'><table class='tlr-table'><thead><tr>",
    ]
    parts += [f"<th>{h}</th>" for h in headers]
    parts.append("</tr></thead><tbody>")
    for row in body:
        parts.append("<tr>")
        parts += [f"<td>{c}</td>" for c in row]
        parts.append("</tr>")
    parts.append("</tbody></table></div>")
    return "".join(parts)


if "assistant_on" not in st.session_state:
    st.session_state["assistant_on"] = False
if "current_page" not in st.session_state:
    st.session_state["current_page"] = "main"

res = st.session_state.get("result")
current_page = st.session_state.get("current_page", "main")

with st.sidebar:
    with st.container(key="nav_main"):
        if st.button("Main page", use_container_width=True, type="secondary", disabled=current_page == "main"):
            st.session_state["current_page"] = "main"
            st.rerun()
    with st.container(key="nav_help"):
        if st.button("Help", use_container_width=True, type="secondary", disabled=current_page == "help"):
            st.session_state["current_page"] = "help"
            st.rerun()
    st.divider()

    if current_page == "main":
        use_rag_state = bool(st.session_state.get("use_rag", True))
        embedding_state = str(st.session_state.get("embedding", "auto"))
        if embedding_state not in {"auto", "openai", "local"}:
            embedding_state = "auto"

        with st.expander("Selections (Inputs & SAP)", expanded=True):
            stored: dict[str, str] = {}
            if use_rag_state:
                try:
                    stored = list_studies(CHROMA_DIR / embedding_state, embedding_state)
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

        with st.expander("Settings", expanded=False):
            st.selectbox("Bootstrap theme", list(BOOTSTRAP_THEMES), key="bootstrap_theme")
            fmt = st.radio("Output format", ["docx", "rtf", "pdf"], horizontal=True, key="fmt")
            dry_run = st.checkbox("Dry run (no LLM calls)", help="Tests parsing and layout without an API key.", key="dry_run")
            st.caption("GenAI gateway credentials and URL are loaded from `.env`.")
            model = st.text_input(
                "GenAI model override", placeholder="Use GENAI_MODEL from .env", disabled=dry_run, key="model_override",
            )
            use_rag = st.checkbox(
                "Use RAG (ChromaDB)", value=True, help="Semantic retrieval of SAP chunks and tables.", key="use_rag"
            )
            embedding = st.radio(
                "Embeddings", ["auto", "openai", "local"], horizontal=True, disabled=not use_rag, key="embedding",
                help="auto = OpenAI/Azure if embedding credentials exist, else a local model.",
            )
            template_file = st.file_uploader("Custom template (YAML)", type=["yaml", "yml"])

        model_messages = [m for m in (res["chat"] if res else []) if m.get("role") == "assistant"]
        status_message_count = 1 if res else 0
        total_messages = len(model_messages) + status_message_count
        indicator = "🟢" if model_messages else "⚪"
        with st.expander(f"Messages {indicator} ({total_messages})", expanded=False):
            if res:
                st.write(f"Report ready for study {res['study']} ({res['sap_chunks']} SAP chunks, {len(res['tables'])} table outputs).")
            else:
                st.caption("No report generated yet.")
            if model_messages:
                for msg in model_messages[-6:]:
                    st.write(msg.get("content", ""))
            else:
                st.caption("No model messages yet.")

            warnings = res["warnings"] if res else []
            if warnings:
                st.caption("Verification warnings")
                for w in warnings:
                    st.warning(f"Verify: {w}")
            if res and res["index"]:
                with st.expander("ChromaDB index", expanded=False):
                    st.dataframe(pd.DataFrame(res["index"], columns=["Collection", "Items"]), hide_index=True)
            if res:
                with st.expander("Detected table outputs", expanded=False):
                    st.dataframe(pd.DataFrame(res["tables"], columns=["Type", "Number", "Title", "Pages"]), hide_index=True)

        st.divider()
        assistant_on = st.toggle(
            "AI assistant", key="assistant_on", disabled=not bool(res),
            help="Floating chat that revises the report from your feedback.",
        )
        ready = bool(reuse or (use_samples and SAMPLES_OK) or (not use_samples and sap_up and tables_up))
        with st.container(key="action_controls"):
            generate_clicked = st.button("Generate report", type="primary", disabled=not ready, use_container_width=True)
            if res:
                st.download_button(
                    "Download report", render(res["blocks"], res["fmt"]), f"csr_report.{res['fmt']}", MIME[res["fmt"]],
                    use_container_width=True,
                )

if current_page == "help":
    st.subheader("Help — Top Line Report Generator")
    st.markdown(
        """
### 1) Overview
The **Top Line Report Generator** automates creation of a draft top-line report from:
- a **Statistical Analysis Plan (SAP)** PDF, and
- key **efficacy and safety table outputs (TLFs)** in PDF form,
using a configurable template and optional retrieval-augmented generation (RAG).

In practical terms, it transforms source clinical documents into structured report content,
supports semantic retrieval to ground section drafting, and exports a formatted report
(`.docx`, `.rtf`, or `.pdf`).
"""
    )

    st.markdown(
        """
### 2) End-to-End Workflow (Logical Sequence)
#### Step A — Input Ingestion
1. Select a previously indexed study **or** upload fresh files.
2. Provide SAP and one or more table PDFs (or use sample files).
3. Optionally enter/confirm Study ID for scoping and consistency checks.

#### Step B — Parsing & Structuring
1. SAP is parsed into page-tagged text chunks.
2. Table PDFs are parsed into table objects with:
   - table number/type/title,
   - page spans,
   - raw text,
   - normalized row/cell structure.
3. Multi-row table headers are merged to improve downstream rendering and extraction quality.

#### Step C — Study Validation
1. The app detects study identifiers in SAP/tables.
2. It resolves a final study context and flags potential mismatch conditions.

#### Step D — Vectorization, Embedding, and Indexing (RAG path)
1. Text units (SAP chunks, table snippets/metadata) are vectorized via selected embedding backend.
2. Embeddings are stored in ChromaDB collections under the active study.
3. Re-indexing is idempotent through content hashing in collection naming.

#### Step E — Retrieval & Section Drafting
1. For each report section, the app retrieves relevant SAP/table evidence.
2. Context is passed to the model with strict grounding instructions.
3. Draft narrative paragraphs are generated and annotated by section logic.

#### Step F — Review & Revision
1. Generated blocks are shown in-app.
2. AI Assistant (optional visibility) can apply targeted revision edits.
3. Warnings are surfaced for number/support mismatches when detected.

#### Step G — Export
1. Final report blocks are rendered to selected output format.
2. Download the report directly from the sidebar controls.
"""
    )

    st.markdown(
        """
### 3) ChromaDB Schema (Operational View)
The app uses two study-scoped collection families:
- **SAP collection**: chunk-level evidence
- **Table collection**: table-level evidence and reconstruction metadata

Collection naming pattern:
`csr-<study-slug>-<content-hash>-<sap|tbl>-<oai|loc>`

ID patterns:
- SAP chunk ID: `sap:<source-slug>:p<page>:c<n>`
- Table ID: `tbl:<number>:<source-slug>:p<page>`
"""
    )

    st.code(
        """-- Collection metadata (both SAP and TBL collections)
{
  "study_id": "<study-id>",
  "kind": "sap | tbl",
  "source": "<source-file-name>",
  "indexed_at": "<UTC timestamp>",
  "hnsw:space": "cosine"
}

-- SAP document metadata (per chunk)
{
  "type": "sap",
  "study_id": "<study-id>",
  "source": "<sap-file>",
  "page": <int>
}

-- Table document metadata (per table output)
{
  "type": "<table|listing|figure lowercase>",
  "study_id": "<study-id>",
  "number": "<table number>",
  "title": "<table title>",
  "source": "<table-pdf-file>",
  "pages": "1,2,3",
  "text": "<full extracted table text>",
  "rows_json": "<json-serialized rows>"
}""",
        language="json",
    )

    st.markdown(
        """
### 4) Key Application Surfaces
- **Selections (Inputs & SAP)**: choose indexed study or upload documents.
- **Settings**: output type, dry-run, model override, RAG backend and embedding mode, template file.
- **Messages**: final run status + assistant feedback + verification warnings.
- **AI Assistant Toggle**: show/hide floating revision assistant.
- **Report Review Pane**: rendered section content and tables.
"""
    )

    st.markdown(
        """
### 5) Contributors
- Aditya Tella
- Shawn Hopkins
- `<other guy>` (name pending confirmation)
"""
    )

    st.info("Use **Main page** in the sidebar to return to report generation.")
    st.stop()


def generate() -> dict:
    llm = LLM(model or None, dry_run)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if template_file:
            tpl_path = tmp_dir / "template.yaml"
            tpl_path.write_bytes(template_file.getvalue())
        else:
            tpl_path = ROOT / "template.yaml"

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
        blocks, warnings = build_report(load_template(str(tpl_path)), sap, tables, llm, store)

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


if generate_clicked:
    try:
        with st.spinner("Reading PDFs and drafting sections..."):
            st.session_state["result"] = generate()
        st.rerun()
    except Exception as exc:
        st.session_state.pop("result", None)
        st.error(f"Generation failed: {exc}")

res = st.session_state.get("result")
if not res:
    st.info("Choose inputs in the left panel and click Generate report.")
if res:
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
                    st.markdown(_render_table_html(b.rows), unsafe_allow_html=True)
                elif b.kind == "pre":
                    st.code(b.text, language=None)
