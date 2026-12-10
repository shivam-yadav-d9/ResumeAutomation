import tempfile
from pathlib import Path
import streamlit as st
from config import settings
from modules.ingestion import ingest
from services import batch_processor as bp
from ui.components import can_write
from utils.helpers import safe_filename


def render():
    st.title("⬆️ Upload resumes")
    if not can_write():
        st.warning("Your role cannot upload."); return
    user = st.session_state["user"]
    tab1, tab2, tab3 = st.tabs(["Files (PDF/DOCX/TXT)", "ZIP archive", "Excel / CSV with links"])
    work = Path(tempfile.mkdtemp(prefix="up_", dir=settings.STORAGE_DIR))

    with tab1:
        files = st.file_uploader("Select resumes", type=["pdf", "docx", "txt"], accept_multiple_files=True)
        if st.button("Process files", disabled=not files):
            bid = bp.create_batch(user["id"], "files")
            for f in files:
                p = settings.ORIGINALS_DIR / f"{bid}_{safe_filename(f.name)}"
                p.write_bytes(f.getbuffer())
                if ingest.magic_ok(p): bp.register_file(bid, p, f.name)
                else: bp.register_failed(bid, "file content does not match its extension", source_file_name=f.name)
            _run(bid)

    with tab2:
        z = st.file_uploader("ZIP file (nested folders allowed)", type=["zip"])
        if st.button("Process ZIP", disabled=not z):
            zp = work / "upload.zip"; zp.write_bytes(z.getbuffer())
            bid = bp.create_batch(user["id"], "zip")
            try:
                n = len(bp.register_zip(bid, zp, work / "zip"))
                st.write(f"{n} resume files accepted from ZIP.")
                _run(bid)
            except Exception as e:
                st.error(f"ZIP rejected: {e}")

    with tab3:
        x = st.file_uploader("Excel/CSV containing resume URLs", type=["xlsx", "xls", "csv"])
        st.caption('Excel cells labeled "View" are supported when they contain a resume hyperlink. Only public links can be downloaded.')
        if x:
            sheets = ingest.read_tabular(x, x.name)
            mapping = {}
            for name, d in sheets.items():
                auto = ingest.detect_url_columns(d)
                cols = st.multiselect(f"URL columns in '{name}' (auto-detected, adjust if needed)", list(d.columns), default=auto, key=f"m_{name}")
                if cols: mapping[name] = cols
            links = ingest.collect_links(sheets, mapping) if mapping else []
            if links:
                import pandas as pd
                ld = pd.DataFrame(links)
                st.write(ld["url_status"].value_counts().to_dict())
                st.info("These links are only a preview. Click below to create a batch, download the resumes, and analyze them.")
                if st.button("Download & process links"):
                    bid = bp.create_batch(user["id"], "excel")
                    bar = st.progress(0.0, "Downloading...")
                    bp.register_links(bid, links, x.name, progress=lambda p: bar.progress(p, "Downloading..."))
                    _run(bid)
                st.dataframe(ld.head(200), use_container_width=True)
                st.caption("Only public links are downloaded. Private Drive/OneDrive links are reported as access-denied (OAuth integration is a later phase).")


def _run(bid):
    bar = st.progress(0.0, "Analyzing...")
    stats = bp.process_batch(bid, progress=lambda p, t: bar.progress(p, f"Analyzing {t}"))
    bar.progress(1.0, "Done")
    st.success(f"Batch {bid} finished: {stats}")
    st.cache_data.clear()
