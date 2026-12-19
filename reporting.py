"""Excel/CSV rendering for the app; no changes to the matching classifications."""
import io
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

STATUS = ["Confirmed Match", "Potential Match", "Review Required", "No Match"]
COLORS = {
    "Confirmed Match": ("DCFCE7", "166534"),
    "Potential Match": ("DBEAFE", "1E40AF"),
    "Review Required": ("FEF3C7", "92400E"),
    "No Match": ("FEE2E2", "991B1B"),
}
NAVY = "0B1F3A"

def combine_results(source, results):
    """Keep exact source column labels and generate collision-free output names."""
    frame = pd.DataFrame(results)
    used = set(source.columns)
    names = {}
    for col in frame.columns:
        actual = col
        while actual in used:
            actual = "Result - " + actual
        names[col] = actual
        used.add(actual)
    return pd.concat([source.reset_index(drop=True), frame.rename(columns=names)], axis=1), names


def safe_for_export(df):
    """Neutralize spreadsheet formula injection without mutating displayed data."""
    def clean(v):
        return "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else v
    out = df.copy()
    for i in range(len(out.columns)):
        out.isetitem(i, out.iloc[:, i].map(clean))
    used = set()
    headers = []
    for h in out.columns:
        label = clean(str(h))
        while label in used:
            label = "Result - " + label
        used.add(label)
        headers.append(label)
    out.columns = headers
    return out


def create_excel(result, candidates, settings, names):
    status_col = names["Match Status"]
    counts = result[status_col].value_counts().reindex(STATUS, fill_value=0)
    summary_rows = [("Total input records", len(result))]
    summary_rows += [(status, int(counts[status])) for status in STATUS]
    for field in ("Follow-up", "Repeated Source", "Reference Duplicate", "Shared Reference"):
        summary_rows.append((field, int(result[names[field]].eq("Yes").sum())))
    summary_rows.append(("Ranked candidate rows", len(candidates)))
    summary = pd.DataFrame(summary_rows, columns=["Metric", "Records"])
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for label, df in (("Results", result), ("Candidates", candidates), ("Settings", settings), ("Summary", summary)):
            safe_for_export(df).to_excel(writer, sheet_name=label, index=False)
        for sheet in writer.book:
            sheet.freeze_panes = "A2"
            sheet.sheet_view.showGridLines = False
            if sheet.max_column and sheet.max_row > 1:
                sheet.auto_filter.ref = sheet.dimensions
            sheet.row_dimensions[1].height = 26
            header_map = {}
            for cell in sheet[1]:
                cell.fill = PatternFill("solid", fgColor=NAVY)
                cell.font = Font(name="Calibri", size=11, color="FFFFFF", bold=True)
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                header_map[cell.value] = cell.column
            for col_idx in range(1, sheet.max_column+1):
                # Bounded width; long review reasons wrap instead of producing massive sheets.
                column = get_column_letter(col_idx)
                header = str(sheet.cell(1, col_idx).value or "")
                # Width sampling bounds work on larger exports.
                values = (str(sheet.cell(i,col_idx).value or "") for i in range(2, min(sheet.max_row, 250)+1))
                width = max([len(header)+3]+[min(len(v)+2, 60) for v in values])
                sheet.column_dimensions[column].width = max(13,min(width,60))
            for row in sheet.iter_rows(min_row=2):
                for cell in row:
                    cell.font = Font(name="Calibri", size=11, color="172B4D")
                    cell.alignment = Alignment(vertical="center")
                    if cell.row % 2 == 0:
                        cell.fill = PatternFill("solid", fgColor="F3F6FA")
                    if cell.value in COLORS:
                        bg,fg=COLORS[cell.value]
                        cell.fill=PatternFill("solid",fgColor=bg)
                        cell.font=Font(name="Calibri",size=11,bold=True,color=fg)
                    if cell.value == "Yes" and sheet.title == "Results" and cell.column in [
                        header_map.get(names[field]) for field in ("Follow-up","Repeated Source","Reference Duplicate","Shared Reference")
                    ]:
                        cell.fill=PatternFill("solid",fgColor="FEF3C7")
                        cell.font=Font(name="Calibri",size=11,bold=True,color="92400E")
                    if cell.column == header_map.get(names.get("Review Reason")):
                        cell.alignment=Alignment(vertical="center",wrap_text=True)
                        if cell.value:
                            sheet.row_dimensions[cell.row].height= max(18, 15*(len(str(cell.value))//50+1))
                    if (str(sheet.cell(1,cell.column).value or "").endswith("Score") or
                        str(sheet.cell(1,cell.column).value or "").endswith("Candidate Gap")) and isinstance(cell.value,(float,int)):
                        cell.number_format = "0.00"
    return buffer.getvalue()
