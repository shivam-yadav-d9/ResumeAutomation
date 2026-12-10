import streamlit as st
from services import candidate_service as cs, export_service as ex


def render():
    st.title("📥 Reports & exports")
    st.subheader("Filtered candidate export")
    c1, c2 = st.columns(2)
    mn = c1.number_input("Min experience (yrs)", 0.0, 40.0, 0.0)
    lvl = c2.selectbox("Education level", ["", "UG", "PG"])
    d = cs.candidates_df(min_exp=mn, level=lvl or None)
    st.dataframe(d, use_container_width=True, hide_index=True)
    a, b, c = st.columns(3)
    a.download_button("CSV", ex.to_csv_bytes(d), "candidates.csv", "text/csv")
    b.download_button("Excel", ex.to_excel_bytes({"Candidates": d}), "candidates.xlsx")
    c.download_button("Management summary (Excel)", ex.to_excel_bytes(ex.management_summary()), "management_summary.xlsx")
