"""Prettified Excel export for the vulnerability findings pages.

A workbook has three sheets: Summary, Code and Image. Image is included only
when image findings exist ("if applicable"); Code is always present so the
code-scan slice is never silently dropped.

Callers hand in a `meta` dict (scope + gate headline) and a list of findings,
which may be Django `Finding` model instances or the plain dicts the per-run
blob loader produces. `normalize_findings` flattens either shape.
"""
import io
import re
from datetime import datetime

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "UNKNOWN": 4}
SEV_ROWS = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]

# Palette -- status colours (labelled everywhere, never colour-alone).
INK = "1F2733"          # near-black text
BRAND = "243B6B"        # deep indigo banner
BRAND_2 = "32508C"      # lighter indigo
HEAD = "3B4A63"         # table header fill
ZEBRA = "F3F5F9"        # alt row
LINE = "D9DEE8"         # grid line
MUTED = "8B93A7"        # secondary text
FIX_OK = "1E7D45"       # fix available (green)
PASS = "1E7D45"
FAIL = "B4232A"
SEV_FILL = {
    "CRITICAL": "B4232A",
    "HIGH": "D9641E",
    "MEDIUM": "C9961B",
    "LOW": "5B6472",
    "UNKNOWN": "8B93A7",
}

_thin = Side(style="thin", color=LINE)
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)


def normalize_findings(items):
    """Flatten Finding instances or blob dicts into uniform export rows."""
    rows = []
    for f in items:
        if isinstance(f, dict):
            kind = (f.get("kind") or "").lower()
            get = f.get
            rows.append({
                "kind": kind,
                "severity": (get("severity") or "UNKNOWN").upper(),
                "vuln_id": get("vuln_id") or get("id") or "",
                "pkg": get("pkg") or "",
                "where": get("target") or "",
                "installed": get("installed") or "",
                "fixed": get("fixed") or "",
                "title": get("title") or "",
                "url": get("url") or "",
            })
        else:
            scan = getattr(f, "scan", None)
            kind = (getattr(scan, "kind", "") or "").lower()
            rows.append({
                "kind": kind,
                "severity": (f.severity or "UNKNOWN").upper(),
                "vuln_id": f.vuln_id or "",
                "pkg": f.pkg or "",
                "where": f.target or "",
                "installed": f.installed or "",
                "fixed": f.fixed or "",
                "title": f.title or "",
                "url": f.url or "",
            })
    rows.sort(key=lambda r: (SEV_ORDER.get(r["severity"], 5), r["pkg"].lower(),
                             r["vuln_id"]))
    return rows


def _fill(hex_):
    return PatternFill("solid", fgColor=hex_)


def _sev_cell(cell, sev):
    cell.value = sev
    cell.fill = _fill(SEV_FILL.get(sev, SEV_FILL["UNKNOWN"]))
    cell.font = Font(bold=True, color="FFFFFF", size=10)
    cell.alignment = Alignment(horizontal="center", vertical="center")
    cell.border = BORDER


def _banner(ws, text, sub, ncols):
    last = get_column_letter(ncols)
    ws.merge_cells(f"A1:{last}1")
    c = ws["A1"]
    c.value = text
    c.fill = _fill(BRAND)
    c.font = Font(bold=True, color="FFFFFF", size=16)
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30
    ws.merge_cells(f"A2:{last}2")
    c2 = ws["A2"]
    c2.value = sub
    c2.fill = _fill(BRAND_2)
    c2.font = Font(color="FFFFFF", size=10)
    c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 18


def _summary_sheet(wb, meta, rows):
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    _banner(ws, "Security Findings Export",
            f"{meta.get('title', '')} · {meta.get('subtitle', '')}".strip(" ·"), 4)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 42
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 30

    r = 4
    ws.cell(r, 1, "Scope").font = Font(bold=True, size=12, color=INK)
    r += 1
    scope = list(meta.get("scope", []))
    scope.append(("Generated", meta.get("generated") or datetime.utcnow()
                  .strftime("%Y-%m-%d %H:%M UTC")))
    if meta.get("source_label"):
        scope.append(("View", meta["source_label"]))
    for label, value in scope:
        lc = ws.cell(r, 1, label)
        lc.font = Font(bold=True, color=MUTED, size=10)
        vc = ws.cell(r, 2, str(value))
        vc.font = Font(color=INK, size=10)
        vc.alignment = Alignment(horizontal="left")
        r += 1

    gate = meta.get("gate")
    if gate:
        r += 1
        ws.cell(r, 1, "Gate").font = Font(bold=True, size=12, color=INK)
        r += 1
        passed = gate.get("passed")
        status = gate.get("label") or ("GATE PASS" if passed else "BELOW GATE")
        sc = ws.cell(r, 1, status)
        sc.fill = _fill(PASS if passed else FAIL)
        sc.font = Font(bold=True, color="FFFFFF", size=11)
        sc.alignment = Alignment(horizontal="center")
        combined = gate.get("combined")
        cc = ws.cell(r, 2, f"{combined}% combined vs {gate.get('threshold', 80)}% threshold"
                     if combined is not None else "not evaluated")
        cc.font = Font(bold=True, size=11, color=(PASS if passed else FAIL))
        r += 1
        for lbl, key in (("Code score", "code"), ("Image score", "image")):
            v = gate.get(key)
            if v is None:
                continue
            ws.cell(r, 1, lbl).font = Font(bold=True, color=MUTED, size=10)
            ws.cell(r, 2, f"{v}%").font = Font(color=INK, size=10)
            r += 1
        if gate.get("weights"):
            ws.cell(r, 1, "Weighting").font = Font(bold=True, color=MUTED, size=10)
            ws.cell(r, 2, gate["weights"]).font = Font(color=INK, size=10)
            r += 1

    # Severity breakdown with an in-cell data bar.
    r += 1
    ws.cell(r, 1, "Findings by severity").font = Font(bold=True, size=12, color=INK)
    r += 1
    hdr = r
    for i, h in enumerate(("Severity", "Count", "Fixable", "No fix")):
        c = ws.cell(r, 1 + i, h)
        c.fill = _fill(HEAD)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.alignment = Alignment(horizontal="center")
        c.border = BORDER
    r += 1
    counts = {s: {"n": 0, "fix": 0, "nofix": 0} for s in SEV_ROWS + ["UNKNOWN"]}
    for row in rows:
        b = counts.setdefault(row["severity"], {"n": 0, "fix": 0, "nofix": 0})
        b["n"] += 1
        if row["fixed"]:
            b["fix"] += 1
        else:
            b["nofix"] += 1
    data_start = r
    for sev in SEV_ROWS:
        b = counts[sev]
        _sev_cell(ws.cell(r, 1), sev)
        for col, val in ((2, b["n"]), (3, b["fix"]), (4, b["nofix"])):
            cc = ws.cell(r, col, val)
            cc.alignment = Alignment(horizontal="center")
            cc.border = BORDER
            cc.font = Font(color=INK, size=10)
        r += 1
    data_end = r - 1
    tc = ws.cell(r, 1, "TOTAL")
    tc.font = Font(bold=True, color=INK, size=10)
    tc.border = BORDER
    for col, val in ((2, sum(counts[s]["n"] for s in SEV_ROWS)),
                     (3, sum(counts[s]["fix"] for s in SEV_ROWS)),
                     (4, sum(counts[s]["nofix"] for s in SEV_ROWS))):
        cc = ws.cell(r, col, val)
        cc.font = Font(bold=True, color=INK, size=10)
        cc.alignment = Alignment(horizontal="center")
        cc.border = BORDER
    if data_end >= data_start:
        ws.conditional_formatting.add(
            f"B{data_start}:B{data_end}",
            DataBarRule(start_type="num", start_value=0, end_type="max",
                        color=BRAND_2, showValue=True))
    ws.freeze_panes = "A3"
    return ws


def _table_sheet(wb, title, banner_sub, rows):
    ws = wb.create_sheet(title)
    ws.sheet_view.showGridLines = False
    cols = ["Severity", "CVE", "Package", "Where", "Installed", "Fixed in", "Title"]
    widths = [12, 20, 22, 46, 20, 20, 60]
    _banner(ws, f"{title} findings", banner_sub, len(cols))
    for i, w in enumerate(widths):
        ws.column_dimensions[get_column_letter(i + 1)].width = w
    hr = 4
    for i, h in enumerate(cols):
        c = ws.cell(hr, i + 1, h)
        c.fill = _fill(HEAD)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        c.border = BORDER
    ws.row_dimensions[hr].height = 20

    r = hr + 1
    if not rows:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(cols))
        e = ws.cell(r, 1, "No findings for this scan type.")
        e.font = Font(italic=True, color=MUTED, size=10)
        e.alignment = Alignment(horizontal="center")
        ws.freeze_panes = f"A{hr + 1}"
        return ws
    for idx, row in enumerate(rows):
        _sev_cell(ws.cell(r, 1), row["severity"])
        cve = ws.cell(r, 2, row["vuln_id"])
        if row["url"]:
            cve.hyperlink = row["url"]
            cve.font = Font(color="2457C7", underline="single", size=10)
        else:
            cve.font = Font(color=INK, size=10)
        ws.cell(r, 3, row["pkg"]).font = Font(color=INK, size=10)
        ws.cell(r, 4, row["where"]).font = Font(color=INK, size=9,
                                                name="Consolas")
        ws.cell(r, 5, row["installed"]).font = Font(color=INK, size=10)
        if row["fixed"]:
            fx = ws.cell(r, 6, row["fixed"])
            fx.font = Font(bold=True, color=FIX_OK, size=10)
        else:
            fx = ws.cell(r, 6, "no fix yet")
            fx.font = Font(italic=True, color=MUTED, size=10)
        ws.cell(r, 7, row["title"]).font = Font(color=INK, size=10)
        fill = _fill(ZEBRA) if idx % 2 else None
        for col in range(2, len(cols) + 1):
            cell = ws.cell(r, col)
            cell.border = BORDER
            cell.alignment = Alignment(horizontal="left", vertical="center",
                                       wrap_text=(col == 7), indent=1)
            if fill and col != 6:
                cell.fill = fill
        r += 1
    ws.freeze_panes = f"A{hr + 1}"
    ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(cols))}{r - 1}"
    return ws


def findings_workbook(meta, rows):
    """Build the workbook. `rows` is the output of `normalize_findings`."""
    wb = Workbook()
    _summary_sheet(wb, meta, rows)
    code = [r for r in rows if r["kind"] == "code"]
    image = [r for r in rows if r["kind"] == "image"]
    sub = f"{meta.get('title', '')} · {meta.get('subtitle', '')}".strip(" ·")
    _table_sheet(wb, "Code", sub, code)
    if image:  # "if applicable"
        _table_sheet(wb, "Image", sub, image)
    return wb


def _slug(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-") or "export"


def findings_xlsx(meta, items, filename):
    """End-to-end: normalize, build, and return an .xlsx HttpResponse."""
    rows = normalize_findings(items)
    wb = findings_workbook(meta, rows)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument."
                     "spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{_slug(filename)}.xlsx"'
    return resp
