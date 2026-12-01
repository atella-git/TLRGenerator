"""Help page for the Top Line Report Generator."""
from __future__ import annotations

from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
LOGO_PATH = ROOT / "resources" / "pfe.png"
BOOTSTRAP_THEMES = {
    "Flatly": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/flatly/bootstrap.min.css",
    "Cerulean": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/cerulean/bootstrap.min.css",
    "Cosmo": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/cosmo/bootstrap.min.css",
    "Darkly": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/darkly/bootstrap.min.css",
    "Lumen": "https://cdn.jsdelivr.net/npm/bootswatch@5.3.3/dist/lumen/bootstrap.min.css",
}

st.set_page_config(page_title="TLR Help", layout="wide")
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
    }}
    .tlr-app-subtitle {{
        color: #5f6b7a;
        margin-bottom: .8rem;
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

with st.sidebar:
    with st.container(key="nav_main"):
        if st.button("Main page", use_container_width=True):
            st.switch_page("app.py")
    with st.container(key="nav_help"):
        st.button("Help", use_container_width=True, disabled=True)
    st.divider()
    st.caption("Help content is placeholder text for now.")

logo_col, title_col = st.columns([1, 12])
with logo_col:
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=72)
with title_col:
    st.markdown(
        "<h1 class='tlr-app-title'><i class='bi bi-life-preserver'></i> Top Line Report Generator — Help</h1>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div class='tlr-app-subtitle'>This page contains starter help text and will be expanded in the next update.</div>",
        unsafe_allow_html=True,
    )

st.subheader("Getting Started")
st.write(
    "Use the Main page to select SAP and table inputs, generate a report, review extracted content, and download the output file."
)

st.subheader("Current Placeholder Guidance")
st.write("1. Choose your study inputs on the Main page.")
st.write("2. Generate the report and review warnings/messages.")
st.write("3. Use the AI assistant toggle to show or hide revision chat.")
st.write("4. Download the report after generation.")
