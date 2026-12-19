"""Streamlit interface for an independent, local data-matching portfolio tool."""
from pathlib import Path
import io
from hashlib import sha256
from time import perf_counter

import pandas as pd
import streamlit as st

from matcher import Config, match_records
from reporting import STATUS, combine_results, create_excel, safe_for_export

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Intelligent Data Matching Tool", page_icon="🔍", layout="wide")
st.title("Intelligent Data Matching Tool")
st.caption("Record linkage and data quality | Version 2.1")
st.info("Use synthetic or authorized data only. Results suggest possible matches; they do not establish identity or merge records.")

def read_data(data, name):
    if name.lower().endswith(".xlsx"):
        df = pd.read_excel(io.BytesIO(data), dtype=str, keep_default_na=False, engine="openpyxl")
    elif name.lower().endswith(".csv"):
        try:
            df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8-sig")
        except UnicodeDecodeError:
            df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="latin1")
    else:
        raise ValueError("Select a CSV or XLSX file.")
    df.columns = [str(c).strip() for c in df.columns]
    if df.columns.duplicated().any():
        raise ValueError("Column names must be unique after trimming whitespace.")
    if df.empty:
        raise ValueError("File has no data rows.")
    return df.fillna("")

def preferred(columns, names):
    lower = {c.casefold(): c for c in columns}
    return next((columns.index(lower[n]) for n in names if n in lower), 0)

with st.sidebar:
    st.header("Matching rules")
    threshold = st.slider("Minimum combined score", 0, 100, 75)
    min_name = st.slider("Minimum name similarity", 50, 100, 80)
    name_pct = st.slider("Name weight (%)", 40, 90, 70)
    st.caption(f"Date of birth weight: {100-name_pct}%")
    tolerance = st.slider("DOB tolerance (days)", 0, 7, 3)
    gap = st.slider("Ambiguity gap (score points)", 0, 10, 3)
    top_n = st.selectbox("Candidates per record", [1, 3, 5], index=1)
    order = st.selectbox("Non-ISO date format", ["DMY", "MDY"], format_func=lambda x: "Day / month / year" if x=="DMY" else "Month / day / year")
    st.caption("Exact name and DOB with no ambiguity are required for the confirmed classification.")
    config = Config(threshold, name_pct/100, min_name, tolerance, gap, order)

st.header("1. Choose datasets")
mode = st.radio("Data source", ["Try sample data", "Upload my own files"], horizontal=True)
if mode == "Try sample data":
    source_path = ROOT / "sample_data" / "input_records.csv"
    ref_path = ROOT / "sample_data" / "reference_records.csv"
    a, b = source_path.read_bytes(), ref_path.read_bytes()
    an, bn = source_path.name, ref_path.name
    x, y = st.columns(2)
    x.download_button("Download sample input CSV", a, an, "text/csv")
    y.download_button("Download sample reference CSV", b, bn, "text/csv")
else:
    x, y = st.columns(2)
    f1 = x.file_uploader("Input records (CSV or Excel)", type=["csv","xlsx"], key="input")
    f2 = y.file_uploader("Reference records (CSV or Excel)", type=["csv","xlsx"], key="reference")
    if not f1 or not f2:
        st.stop()
    a, b, an, bn = f1.getvalue(), f2.getvalue(), f1.name, f2.name
try:
    source, ref = read_data(a, an), read_data(b, bn)
except Exception as exc:
    st.error(f"Cannot read dataset: {exc}")
    st.stop()
if min(len(source.columns), len(ref.columns)) < 2:
    st.error("Each dataset needs at least two different columns for name and DOB.")
    st.stop()

data_key = sha256(a).hexdigest()[:12] + sha256(b).hexdigest()[:12]
st.header("2. Map columns")
l, r = st.columns(2)
sc, rc = list(source.columns), list(ref.columns)
with l:
    st.subheader(f"Input: {len(source):,} records")
    sn = st.selectbox("Input name column", sc, index=preferred(sc,["full name","name"]), key="sn"+data_key)
    sd = st.selectbox("Input DOB column", sc, index=preferred(sc,["dob","date of birth","birthdate"]), key="sd"+data_key)
    st.dataframe(source.head(5), hide_index=True, use_container_width=True)
with r:
    st.subheader(f"Reference: {len(ref):,} records")
    rn = st.selectbox("Reference name column", rc, index=preferred(rc,["full name","name"]), key="rn"+data_key)
    rd = st.selectbox("Reference DOB column", rc, index=preferred(rc,["dob","date of birth","birthdate"]), key="rd"+data_key)
    id_options = [None] + rc
    id_idx = next((i for i,c in enumerate(id_options) if c and c.casefold() in {"recordid","record id","id","individualid"}), 0)
    ri = st.selectbox("Reference ID (optional)", id_options, index=id_idx, key="ri"+data_key, format_func=lambda v: "Use generated row IDs" if v is None else v)
    st.dataframe(ref.head(5), hide_index=True, use_container_width=True)

if sn == sd or rn == rd:
    st.error("Select distinct name and date-of-birth columns in each dataset.")
    st.stop()
if ri in (rn, rd):
    st.error("Reference ID must be distinct from the name and DOB columns.")
    st.stop()
pairs = len(source) * len(ref)
st.caption(f"{pairs:,} possible record comparisons. This version compares all pairs.")
if pairs > 1_000_000:
    st.error("This prototype supports up to 1 million record comparisons per run. Use smaller files until blocking/indexing is implemented.")
    st.stop()
# A change to any input or setting invalidates old results.
signature = (data_key, sn, sd, rn, rd, ri, config, top_n)
if st.button("Run matching", type="primary"):
    # Clear previous results before running so failures cannot show stale output.
    st.session_state.pop("match_run_v21", None)
    st.session_state.pop("excel_run_v21", None)
    progress_bar = st.progress(0, text="Preparing comparison...")
    start_time = perf_counter()
    def update_progress(current, total):
        if current == total or current % max(1, total // 50) == 0:
            progress_bar.progress(current / total, text=f"Comparing {current:,} of {total:,} input records")
    try:
        results, candidates = match_records(
            source.to_dict("records"), ref.to_dict("records"),
            sn, sd, rn, rd, ri, config, top_n, progress=update_progress
        )
        combined, names = combine_results(source, results)
        elapsed = perf_counter() - start_time
        st.session_state["match_run_v21"] = (
            signature, combined, pd.DataFrame(candidates), names, elapsed
        )
    except Exception as exc:
        st.error(f"Matching could not complete: {exc}")
        st.stop()
    finally:
        progress_bar.empty()

saved = st.session_state.get("match_run_v21")
if not saved or saved[0] != signature:
    st.stop()
_, result, candidates, names, elapsed = saved
st.divider()
st.header("3. Results")
status_col = names["Match Status"]
counts = result[status_col].value_counts().reindex(STATUS, fill_value=0)
metrics = st.columns(5)
metrics[0].metric("Input records", len(result))
for tile, label in zip(metrics[1:], STATUS):
    tile.metric(label, int(counts[label]))
st.caption(f"Matching time: {elapsed:.3f} seconds  |  {pairs:,} possible comparisons  |  {len(candidates):,} ranked candidates")

review_tab, candidates_tab, export_tab = st.tabs(["Review records", "Ranked candidates", "Export results"])
with review_tab:
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Match distribution")
        chart_data = counts.rename_axis("Status").reset_index(name="Records")
        st.bar_chart(chart_data, x="Status", y="Records", horizontal=True)
    with right:
        st.subheader("Data quality flags")
        st.metric("Repeated input records", int(result[names["Repeated Source"]].eq("Yes").sum()))
        st.metric("Duplicate reference flags", int(result[names["Reference Duplicate"]].eq("Yes").sum()))
        st.metric("Shared reference suggestions", int(result[names["Shared Reference"]].eq("Yes").sum()))
        st.caption("Flags may overlap. Duplicate flags identify possible review issues, not verified duplicates.")
    st.subheader("Record-level results")
    a1, a2 = st.columns([3, 2])
    selected_status = a1.multiselect("Match status", STATUS, default=STATUS)
    focus = a2.selectbox("Review focus", ["All records","Requires follow-up","Repeated input","Reference duplicate","Shared reference"])
    view = result[result[status_col].isin(selected_status)]
    focus_map = {"Requires follow-up":"Follow-up","Repeated input":"Repeated Source",
                 "Reference duplicate":"Reference Duplicate","Shared reference":"Shared Reference"}
    if focus in focus_map:
        view = view[view[names[focus_map[focus]]].eq("Yes")]
    st.caption(f"Showing {len(view):,} of {len(result):,} records")
    st.dataframe(view, hide_index=True, use_container_width=True)

with candidates_tab:
    st.subheader("Ranked candidate records")
    st.caption("These are suggestions, including weak alternatives. Examine the score and evidence before acting.")
    if candidates.empty:
        st.info("No eligible candidate records.")
    else:
        chosen = st.selectbox("Input row", sorted(candidates["Source Row"].unique().tolist()))
        st.dataframe(candidates[candidates["Source Row"] == chosen], hide_index=True, use_container_width=True)

with export_tab:
    st.subheader("Download results")
    st.caption("Exports include all records, not just the filtered view. Spreadsheet-like formulas in text are escaped.")
    settings = pd.DataFrame({
        "Setting":["Combined threshold","Name minimum","Name weight","DOB tolerance",
                   "Ambiguity gap","Date order","Candidates per source","Input records",
                   "Reference records","Possible comparisons","Matching time (seconds)"],
        "Value":[threshold,min_name,name_pct/100,tolerance,gap,order,top_n,
                 len(source),len(ref),pairs,round(elapsed,4)]
    })
    st.dataframe(settings, hide_index=True, use_container_width=True)
    x, y = st.columns(2)
    # Generate only on request; formatting a large workbook can take time.
    if x.button("Prepare formatted Excel"):
        with st.spinner("Formatting Excel report..."):
            try:
                workbook_bytes = create_excel(result, candidates, settings, names)
                st.session_state["excel_run_v21"] = (signature, workbook_bytes)
            except Exception as exc:
                st.error(f"Excel export could not complete: {exc}")
    prepared = st.session_state.get("excel_run_v21")
    if prepared and prepared[0] == signature:
        x.download_button("Download formatted Excel", prepared[1], "matching_results_v21.xlsx",
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    y.download_button("Download CSV results", safe_for_export(result).to_csv(index=False).encode("utf-8-sig"),
                      "matching_results_v21.csv", "text/csv")

st.divider()
st.caption("Portfolio project by Kashinde Mohamedi Hassani")
