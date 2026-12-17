"""
Shared Audit Log reader for lookup_precedent.py and verify_citations.py.

Columns are found by their header text in row 1, not by fixed position. The
workbook gained a "Review Date" column at C, and the old fixed positions read
every field from column C onwards one column to the left (vertical came back
as the date, "suggested" as the flagged original, and so on). Matching on
headers keeps both scripts correct if columns are added or moved again, and
fails loudly if a column they need is missing rather than reading the wrong one.
"""

# field name -> lowercase text the header starts with
HEADER_PREFIXES = {
    "row_id": "row id",
    "source": "source sheet",
    "review_date": "review date",
    "vertical": "vertical",
    "b2c_product_line": "b2c product line",
    "product_family": "product / model family",
    "sku": "specific sku",
    "channel": "channel",
    "round": "review round",
    "stakeholder": "stakeholder",
    "excerpt": "feedback excerpt",
    "original": "flagged original",
    "suggested": "suggested",
    "category": "issue category",
    "split_type": "split type",
    "automatable": "automatable",
    "caused_round": "caused another round",
    "notes": "notes",
}

# Fields the scripts cannot work without. Review Date is optional so older
# copies of the workbook (before that column existed) still load.
REQUIRED = [k for k in HEADER_PREFIXES if k != "review_date"]


def resolve_columns(ws):
    """Map each field name to its 1-based column index by reading row 1."""
    headers = {}
    for c in range(1, ws.max_column + 1):
        v = ws.cell(row=1, column=c).value
        if v is not None:
            headers[c] = " ".join(str(v).split()).lower()

    cols = {}
    for field, prefix in HEADER_PREFIXES.items():
        for c, text in headers.items():
            if text.startswith(prefix):
                cols[field] = c
                break

    missing = [f for f in REQUIRED if f not in cols]
    if missing:
        raise ValueError(
            "Audit Log is missing expected column header(s) for: " + ", ".join(missing)
            + ". Found headers: " + "; ".join(headers.values())
        )
    return cols


def read_rows(ws):
    """Yield one dict per logged Audit Log row (rows with a Source value).

    Row ID is a =ROW()-1 formula. When the workbook was last written by a script
    rather than saved in Excel, that formula has no cached value, so fall back to
    the same calculation instead of returning None (which made every citation of
    a newly added row look fabricated).
    """
    cols = resolve_columns(ws)
    for r in range(2, ws.max_row + 1):
        row = {name: ws.cell(row=r, column=col).value for name, col in cols.items()}
        if not row["source"]:
            continue
        if row["row_id"] is None:
            row["row_id"] = r - 1
        yield row
