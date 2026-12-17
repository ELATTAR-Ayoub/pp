#!/usr/bin/env python3
"""
Filters the Audit Log workbook down to candidate rows by exact/fuzzy field matching
(SKU, product family, vertical, channel, campaign name). This does the "search" —
narrowing thousands of possible rows to a handful — deterministically and fast.

It does NOT decide which candidates are truly relevant to the draft being checked,
or extract the meaning of a match — that's a reading-comprehension step and belongs
to Claude, not this script. Always read the candidates this returns and use judgment
on which ones actually matter; don't just dump this output into a report verbatim.

Usage: python3 lookup_precedent.py <workbook_path> --sku "WPD-900" --vertical "Enterprise"
       --channel "Email" --campaign "CDE_G3_WPD900"
"""
import argparse
import json
import re
import sys

try:
    import openpyxl
except ImportError:
    print("This script requires openpyxl (pip install openpyxl --break-system-packages)", file=sys.stderr)
    sys.exit(1)

from audit_log_columns import read_rows


def _normalize(s):
    """Strip non-alphanumeric chars and lowercase, so 'VB-PMK-001' == 'VBPMK001' == 'vb pmk 001'."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _fuzzy_contains(haystack, needle):
    if not haystack or not needle:
        return False
    if needle.lower() in haystack.lower() or haystack.lower() in needle.lower():
        return True
    # Fallback: normalized match catches formatting differences (hyphens, spaces)
    # that a plain substring check misses — e.g. "VB-PMK-001" vs "VBPMK001".
    norm_h, norm_n = _normalize(haystack), _normalize(needle)
    if norm_n and (norm_n in norm_h or norm_h in norm_n):
        return True
    return False


def lookup_precedent(workbook_path, sku=None, product_family=None, vertical=None,
                      channel=None, campaign=None, max_results=25):
    wb = openpyxl.load_workbook(workbook_path, data_only=True)
    if "Audit Log" not in wb.sheetnames:
        return {"error": "No 'Audit Log' sheet found in workbook", "candidates": []}
    ws = wb["Audit Log"]

    tiers = {"same_campaign": [], "same_sku": [], "same_vertical_channel": []}

    for row in read_rows(ws):
        matched_tier = None
        if campaign and _fuzzy_contains(row["source"], campaign):
            matched_tier = "same_campaign"
        elif sku and (_fuzzy_contains(row["sku"], sku) or _fuzzy_contains(row["product_family"], sku)):
            matched_tier = "same_sku"
        elif product_family and (_fuzzy_contains(row["product_family"], product_family) or _fuzzy_contains(row["sku"], product_family)):
            matched_tier = "same_sku"
        elif vertical and channel and row["vertical"] == vertical and row["channel"] == channel:
            matched_tier = "same_vertical_channel"

        if matched_tier:
            tiers[matched_tier].append(row)

    candidates = (
        tiers["same_campaign"][:max_results]
        + tiers["same_sku"][:max_results]
        + tiers["same_vertical_channel"][:max_results]
    )

    return {
        "counts": {k: len(v) for k, v in tiers.items()},
        "candidates": candidates[:max_results],
        "note": "Tiers are ordered by relevance (same_campaign > same_sku > same_vertical_channel). "
                "Read each candidate's excerpt/suggested fields yourself and judge relevance — "
                "this is a filter, not a final answer.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("workbook_path")
    parser.add_argument("--sku", default=None)
    parser.add_argument("--product-family", default=None)
    parser.add_argument("--vertical", default=None)
    parser.add_argument("--channel", default=None)
    parser.add_argument("--campaign", default=None)
    args = parser.parse_args()

    result = lookup_precedent(
        args.workbook_path, sku=args.sku, product_family=args.product_family,
        vertical=args.vertical, channel=args.channel, campaign=args.campaign,
    )
    print(json.dumps(result, indent=2, default=str))
